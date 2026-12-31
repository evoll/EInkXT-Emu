#!/usr/bin/env python3
"""Drive an unmodified X4 Pro firmware through the native QEMU monitor."""
import argparse, csv, io, json, re, shutil, socket, subprocess, sys, time
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument('--qemu',type=Path,required=True)
p.add_argument('--firmware',type=Path,required=True)
p.add_argument('--sd',type=Path,required=True)
p.add_argument('--evidence',type=Path,required=True)
p.add_argument('--rom-dir',type=Path)
p.add_argument('--offline',action='store_true')
p.add_argument('--pace',type=int,default=500)
a=p.parse_args()
out=a.evidence.resolve();out.mkdir(parents=True,exist_ok=True)
root=Path.cwd()
subprocess.run([sys.executable,'eink-qemu/mkflash.py',str(a.firmware.resolve()),str(out/'flash.bin'),'--machine','x4pro'],check=True)
shutil.copyfile(a.sd,out/'sd.img')
with socket.socket() as reserve:
    reserve.bind(('127.0.0.1',0))
    port=reserve.getsockname()[1]
args=[str(a.qemu.resolve()),'-machine','x4pro,panel=uc8279-68','-icount','shift=0,sleep=on','-display','none','-qmp',f'tcp:127.0.0.1:{port},server=on,wait=off','-net','nic,netdev=nat,model=esp32_wifi','-object',f'filter-dump,id=cap,netdev=nat,file={out}/trace.pcap','-netdev','user,id=nat'+(',restrict=on' if a.offline else ''),'-drive',f'file={out}/flash.bin,if=mtd,format=raw','-drive',f'file={out}/sd.img,if=sd,format=raw,id=sd-card','-chardev','stdio,id=cdc,mux=off','-serial','null','-global','driver=misc.esp32s3.usb_serial_jtag,property=chardev,value=cdc']
if a.rom_dir: args+=['-L',str(a.rom_dir.resolve())]
for g in ['driver=ssi.esp32s3.gpspi,property=transaction-overhead-us,value=0','driver=ssi.esp32s3.gpspi,property=transaction-overhead-ns,value=0','driver=ssi.esp32s3.gpspi,property=buffer-overhead-ns,value=0','driver=ssi.esp32s3.gpspi,property=zero-wire-time,value=on','dwc_sdmmc.timing=off',f'esp32_wifi.rx-frame-us={a.pace}','uc8179.frame-us=1','uc8179.pon-ms=1','uc8179.pof-ms=1','uc8179.busy-ms=1','uc8179.ghosting=off']:
    args+=['-global',g]
with (out/'guest.log').open('wb') as log:
    proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
    try:
        until=time.monotonic()+15
        while True:
            try: sock=socket.create_connection(('127.0.0.1',port),timeout=10);break
            except OSError:
                if proc.poll() is not None or time.monotonic()>until:raise
                time.sleep(.2)
        with sock,sock.makefile('rwb',buffering=0) as f:
            def receive():
                return json.loads(f.readline())
            receive()
            def qmp(cmd,**kwargs):
                f.write(json.dumps({'execute':cmd,'arguments':kwargs}).encode()+b'\n')
                while True:
                    r=receive()
                    if 'error' in r:raise RuntimeError(r)
                    if 'return' in r:return r['return']
            qmp('qmp_capabilities')
            seq=0
            def snapshot(step):
                global seq
                seq+=1
                path=out/f'{seq:03d}-{step}.ppm'
                qmp('screendump',filename=str(path),device='panel',format='ppm')
                tsv=subprocess.check_output(['tesseract',str(path),'stdout','--psm','11','tsv'],stderr=subprocess.DEVNULL,timeout=20).decode()
                lines={}
                for row in csv.DictReader(io.StringIO(tsv),delimiter='\t'):
                    if row['text'].strip():
                        key=tuple(row[n] for n in ('block_num','par_num','line_num'))
                        lines.setdefault(key,[]).append(row)
                labels=[]
                for words in lines.values():
                    label=' '.join(w['text'] for w in words).casefold()
                    x=min(int(w['left']) for w in words); y=min(int(w['top']) for w in words)
                    r=max(int(w['left'])+int(w['width']) for w in words); b=max(int(w['top'])+int(w['height']) for w in words)
                    labels.append((label,(x,y,r,b)))
                text=' '.join(l for l,_ in labels)
                path.with_suffix('.txt').write_text(text)
                print(step,repr(text),flush=True)
                for words in lines.values():
                    for w in words:
                        x,y=int(w['left']),int(w['top'])
                        labels.append((w['text'].casefold(),(x,y,x+int(w['width']),y+int(w['height']))))
                return labels,text
            def touch(x,y):
                for down in (True,False):
                    qmp('input-send-event',events=[{'type':'abs','data':{'axis':'x','value':round(x/479*32767)}},{'type':'abs','data':{'axis':'y','value':round(y/799*32767)}},{'type':'btn','data':{'button':'left','down':down}}])
                    time.sleep(.18)
                time.sleep(2)
            def wait_label(target,timeout=45):
                deadline=time.monotonic()+timeout
                while time.monotonic()<deadline:
                    labels,text=snapshot('find-'+target.replace(' ','-'))
                    for label,(x,y,r,b) in labels:
                        if target in label:return ((x+r)//2,(y+b)//2)
                    time.sleep(2)
                raise RuntimeError(f'missing label {target}')
            def click(target,timeout=45):touch(*wait_label(target,timeout))
            click("settings")
            _, settings=snapshot("settings")
            if "system" not in settings or "2.0.0" not in settings:
                raise RuntimeError("Unexpected baseline firmware")
            click("system")
            click("check for updates")
            click("picsimlabwi",timeout=60)
            deadline=time.monotonic()+120
            target=None
            while time.monotonic()<deadline:
                labels,text=snapshot("release-check")
                if "update failed" in text:
                    guest=(out/"guest.log").read_text(errors="replace")
                    if a.offline and "Starting NTP sync" in guest and "DNS lookup failed: api.github.com" in guest:
                        (out/"result.json").write_text(json.dumps({"result":"offline-negative-control","verified":"guest input, Wi-Fi association, NTP and expected DNS failure"})+"\n")
                        break
                    raise RuntimeError("Guest update check failed")
                match=re.search(r"new version:?\s*v?(\d+\.\d+\.\d+)",text)
                if match and "cancel" in text:
                    cancel={b for label,(_,y,_,b) in labels if label=="cancel" and y>180}
                    candidates=[(x,y,r,b) for label,(x,y,r,b) in labels
                                if label=="update" and len(cancel)==1 and y>max(cancel)]
                    if len(set(candidates))==1:
                        x,y,r,b=candidates[0]
                        target=match.group(1)
                        if target=="2.0.0":raise RuntimeError("No version change")
                        touch((x+r)//2,(y+b)//2)
                        break
                time.sleep(3)
            else:raise RuntimeError("No verified release confirmation")
            if a.offline and target is not None:
                raise RuntimeError("Restricted native network unexpectedly reached public release")
            if not a.offline:
                if target is None:raise RuntimeError("Release confirmation missing")
                method='native-ota-upgrade'
                deadline=time.monotonic()+300
                while time.monotonic()<deadline:
                    _,text=snapshot("install")
                    guest=(out/"guest.log").read_text(errors="replace")
                    if "Update completed" in guest:break
                    if "update failed" in text or "Firmware install failed" in guest:
                        method='native-sd-recovery'
                        print("Guest failed, checking SD recovery")
                        time.sleep(6)
                        qmp("system_reset")
                        click("settings",timeout=75)
                        click("system")
                        click("sd card firmware")
                        click("crosspoint",timeout=30)
                        wait_label("2.1.0",timeout=75)
                        _,prompt=snapshot("confirm-sd")
                        if "firmware" not in prompt or "2.1.0" not in prompt:raise RuntimeError("Wrong firmware")
                        click("yes" if "yes" in prompt else "confirm",timeout=10)
                        time.sleep(18)
                        break
                    time.sleep(4)
                else:raise RuntimeError("OTA did not complete")
                click("settings",timeout=90)
                _,text=snapshot("updated-settings")
                if target not in text:raise RuntimeError("OTA completed but new running version not verified")
                (out/"result.json").write_text(json.dumps({"result":method,"from":"2.0.0","to":target,"screen":text})+"\n")
                print("Verified",method,target,flush=True)
    finally:
        proc.terminate();proc.wait(timeout=10)
        import struct
        trace=out/'trace.pcap'
        if trace.exists():
            with trace.open('rb') as f, (out/'segments.txt').open('w') as report:
                f.read(24)
                while len(header:=f.read(16))==16:
                    sec,usec,length,_=struct.unpack('<IIII',header)
                    packet=f.read(length)
                    if len(packet)>=54 and packet[12:14]==b'\x08\x00' and packet[23]==17:
                        udp=packet[34:]
                        if 53 in struct.unpack('!HH',udp[:4]):
                            data=udp[8:]
                            labels=[]; i=12
                            while i<len(data) and 0<data[i]<=63:
                                labels.append(data[i+1:i+1+data[i]])
                                i+=data[i]+1
                            domain=b'.'.join(labels)
                            if domain not in (b'github.com', b'api.github.com', b'release-assets.githubusercontent.com'):domain=b'other'
                            if len(data)>=12:print(sec,usec,'DNS',domain,'response',data[2]>>7,'rcode',data[3]&15,'answers',int.from_bytes(data[6:8],'big'),file=report)
                    if len(packet)<54 or packet[12:14]!=b'\x08\x00' or packet[23]!=6:continue
                    ip=packet[14:]
                    tcp=ip[4*(ip[0]&15):]
                    if len(tcp)<20:continue
                    src,dst,seq,ack=struct.unpack('!HHII',tcp[:12])
                    print(sec,usec,src,dst,seq,ack,hex(tcp[13]),int.from_bytes(ip[2:4],"big")-4*(ip[0]&15)-4*(tcp[12]>>4),file=report)
            trace.unlink()
        # Evidence contains no firmware/SD images.
        (out/'flash.bin').unlink(missing_ok=True)
        (out/'sd.img').unlink(missing_ok=True)
