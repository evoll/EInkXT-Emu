#[path = "../../src-tauri/src/release_sd.rs"]
mod release_sd;
#[test]
fn live() {
    let (dir,file)=release_sd::download("2.1.0","x4pro").unwrap();
    let card=std::path::PathBuf::from(std::env::var_os("TEST_SD").unwrap());
    let source=dir.path().join(file);
    let summary=eink_core::sd::upload(&card,"/",&[source.clone()],&[]).unwrap();
    println!("Verified and staged {} bytes",summary.bytes);
    assert!(eink_core::sd::upload(&card,"/",&[source],&[]).is_err());
}