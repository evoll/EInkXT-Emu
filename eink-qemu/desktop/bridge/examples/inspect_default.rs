use eink_bridge::{windows_device, windows_profile::Snapshot};
fn main() {
    let guid = windows_device::guid(&std::env::var("PROBE_GUID").unwrap()).unwrap();
    let devices = windows_device::enumerate().expect("enumerate");
    let device = devices.get(&guid).expect("default adapter not found");
    match Snapshot::read(device) {
        Ok(_) => println!("Verified read-only desktop snapshot and restore metadata"),
        Err(e) => {
            eprintln!("Snapshot failed: {}", e.code);
            if let Some(detail) = e.detail.filter(|s| s.starts_with("Network inspection:")) {
                eprintln!("{detail}");
            }
            std::process::exit(1);
        }
    }
}
