use eink_bridge::{windows_device, windows_profile::Snapshot};
fn main() {
    let guid = windows_device::guid(&std::env::var("PROBE_GUID").unwrap()).unwrap();
    let devices = windows_device::enumerate().expect("enumerate");
    let device = devices.get(&guid).expect("default adapter not found");
    match Snapshot::read(device) {
        Ok(snapshot) => {
            println!("Verified read-only desktop snapshot and restore metadata");
            let mut ok=true;
            macro_rules! check { ($stage:expr,$result:expr) => {
                match $result {
                    Ok(_) => println!("{} passed",$stage),
                    Err(e) => {println!("{} failed: {} {}",$stage,e.code,e.message);ok=false;}
                }
            }}
            check!("saved", eink_bridge::windows_saved::Saved::read(device));
            check!("static", eink_bridge::windows_static::validate_source(&snapshot));
            check!("routes", eink_bridge::windows_routes::validate_source(device,&snapshot));
            check!("topology", eink_bridge::windows_topology::Topology::read().and_then(|t|t.require_unbridged(device)));
            if !ok { std::process::exit(1); }
        },
        Err(e) => {
            eprintln!("Snapshot failed: {}", e.code);
            if let Some(detail) = e.detail.filter(|s| s.starts_with("Network inspection:")) {
                eprintln!("{detail}");
            }
            std::process::exit(1);
        }
    }
}
