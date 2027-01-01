//! User-requested recovery for clients that cannot follow a release redirect.
//! No URLs, shell commands or filesystem paths are accepted from the guest.
use eink_core::flash;
use std::io::Read;
use std::process::{Command, Stdio};

const REPO: &str = "crosspoint-reader/crosspoint-reader";
const LIMIT: usize = 16 * 1024 * 1024;

fn get(url: &str, limit: usize) -> Result<Vec<u8>, String> {
    #[cfg(windows)]
    let mut command = {
        use std::{os::windows::process::CommandExt, path::PathBuf};
        let root = std::env::var_os("SystemRoot").ok_or("Missing Windows system directory")?;
        let mut cmd = Command::new(PathBuf::from(root).join("System32").join("curl.exe"));
        cmd.creation_flags(0x08000000);
        cmd
    };
    #[cfg(not(windows))]
    let mut command = Command::new("/usr/bin/curl");
    let mut child = command
        .args(["-q", "--fail", "--silent", "--location", "--max-redirs", "4",
            "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "12",
            "--max-time", "120", "--max-filesize", &limit.to_string(),
            "--user-agent", "EInkXT-Emu", "--url", url])
        .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null())
        .spawn().map_err(|_| "System curl unavailable. Use the browser download link.")?;
    let mut data = Vec::new();
    let result = child.stdout.take().unwrap().take(limit as u64 + 1).read_to_end(&mut data);
    if result.is_err() || data.len() > limit { let _ = child.kill(); }
    let status = child.wait().map_err(|_| "Could not finish the GitHub request.")?;
    if result.is_err() || !status.success() || data.len() > limit {
        return Err("GitHub download failed or exceeded its limit. Check connectivity and GitHub API limits.".into());
    }
    Ok(data)
}

fn name(tag: &str, machine: &str) -> Result<String, String> {
    if !matches!(machine, "x4pro" | "x4classic" | "x4" | "x3") || tag.len() > 32 ||
        tag.split('.').count() != 3 || tag.split('.').any(|v| v.is_empty() || !v.bytes().all(|b| b.is_ascii_digit())) {
        return Err("Unsupported firmware version or device.".into());
    }
    Ok(format!("crosspoint-{tag}-{machine}.bin"))
}

pub fn download(tag: &str, machine: &str) -> Result<(tempfile::TempDir, String), String> {
    let file = name(tag, machine)?;
    let url = format!("https://github.com/{REPO}/releases/download/{tag}/{file}");
    let manifest = get(&format!("https://api.github.com/repos/{REPO}/releases/tags/{tag}"), 1024 * 1024)?;
    let release: serde_json::Value = serde_json::from_slice(&manifest).map_err(|_| "Invalid GitHub response.")?;
    if release["tag_name"] != tag || release["draft"] != false || release["prerelease"] != false {
        return Err("Expected a published stable release.".into());
    }
    let asset = release["assets"].as_array().and_then(|assets| assets.iter().find(|a|
        a["name"] == file && a["browser_download_url"] == url && a["state"] == "uploaded"
    )).ok_or("No matching official release asset.")?;
    let size = asset["size"].as_u64().filter(|n| (24..=LIMIT as u64).contains(n)).ok_or("Invalid asset size.")?;
    let digest = asset["digest"].as_str().and_then(|v| v.strip_prefix("sha256:")).ok_or("Missing SHA-256 digest.")?;
    let data = get(&url, size as usize)?;
    if data.len() as u64 != size || flash::sha256_hex(&data) != digest {
        return Err("Release size or SHA-256 mismatch.".into());
    }
    flash::detect_chip(&data, Some(machine))?;
    flash::validate_app(&data)?;
    let dir = tempfile::tempdir().map_err(|_| "Cannot create a temporary folder.")?;
    std::fs::write(dir.path().join(&file), data).map_err(|_| "Cannot save the verified download.")?;
    Ok((dir, file))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn restrict_release_paths() {
        assert_eq!(name("2.1.0", "x4pro").unwrap(), "crosspoint-2.1.0-x4pro.bin");
        for bad in ["..", "2..1", "2.1.0/other", "2.1.0?query", "2.1.0-rc"] {
            assert!(name(bad, "x4pro").is_err());
        }
        assert!(name("2.1.0", "../other").is_err());
    }
}
