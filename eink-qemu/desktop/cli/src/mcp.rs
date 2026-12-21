//! Minimal MCP stdio adapter for driving the existing CLI.
use crate::EXIT_SETUP;
use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};

fn tools() -> Vec<Value> { vec![
    json!({"name":"emu_start","description":"Start a firmware session. Steps run before the session is returned; use ready as the default.","inputSchema":{"type":"object","properties":{"firmware":{"type":"string","description":"Firmware file or build directory"},"machine":{"type":"string","enum":["x3","x4","x4pro","x4classic","picco"]},"panel":{"type":"string","enum":["uc8279-68","uc8179","ssd1677"]},"wifi":{"type":"boolean"},"sleep":{"type":"string","enum":["on","off"]},"steps":{"type":"array","items":{"type":"string"}}},"required":["firmware"]}}),
    json!({"name":"emu_do","description":"Run one or more CLI steps on an active session.","inputSchema":{"type":"object","properties":{"session":{"type":"string"},"steps":{"type":"array","items":{"type":"string"}}},"required":["steps"]}}),
    json!({"name":"emu_status","description":"Read the status of an active session.","inputSchema":{"type":"object","properties":{"session":{"type":"string"}}}}),
    json!({"name":"emu_stop","description":"Stop an active session.","inputSchema":{"type":"object","properties":{"session":{"type":"string"}}}}),
    json!({"name":"emu_screenshot","description":"Capture and save a screenshot from an active session; returns the output PNG path.","inputSchema":{"type":"object","properties":{"session":{"type":"string"},"name":{"type":"string"}},"required":["name"]}})
] }

fn arg_string<'a>(args: &'a Value, key: &str) -> Result<&'a str, String> {
    args.get(key).and_then(Value::as_str).ok_or_else(|| format!("missing string argument {key}"))
}

async fn cli(args: &[String]) -> Result<String, String> {
    let exe = std::env::current_exe().map_err(|e| format!("cannot locate eink-qemu: {e}"))?;
    let output = tokio::process::Command::new(exe).args(args).output().await
        .map_err(|e| format!("cannot run eink-qemu: {e}"))?;
    let stdout = String::from_utf8_lossy(&output.stdout).trim().to_owned();
    let stderr = String::from_utf8_lossy(&output.stderr).trim().to_owned();
    if output.status.success() {
        Ok(if stdout.is_empty() { stderr.to_string() } else { stdout })
    } else {
        Err(format!("eink-qemu exited {}: {}", output.status, if stderr.is_empty() { stdout } else { stderr.to_string() }))
    }
}

fn session_arg(args: &Value, out: &mut Vec<String>) -> Result<(), String> {
    if let Some(session) = args.get("session").and_then(Value::as_str) {
        out.push("--session".into());
        out.push(session.into());
    }
    Ok(())
}

fn valid_shot_name(name: &str) -> bool {
    !name.is_empty() && name != "." && name != ".." && !name.bytes().any(|byte| byte == b'/' || byte == 92)
}

async fn call_tool(name: &str, args: &Value) -> Result<String, String> {
    let mut command = Vec::<String>::new();
    match name {
        "emu_start" => {
            command.push("start".into());
            command.push(arg_string(args, "firmware")?.into());
            let steps = args.get("steps").and_then(Value::as_array);
            if let Some(items) = steps {
                for step in items { command.push(step.as_str().ok_or("steps must contain only strings")?.into()); }
            } else {
                command.push("ready".into());
            }
            if let Some(machine) = args.get("machine").and_then(Value::as_str) {
                command.extend(["--machine".into(), machine.into()]);
            }
            if let Some(panel) = args.get("panel").and_then(Value::as_str) {
                command.extend(["--panel".into(), panel.into()]);
            }
            if args.get("wifi").and_then(Value::as_bool) == Some(true) { command.push("--wifi".into()); }
            command.extend(["--sleep".into(), args.get("sleep").and_then(Value::as_str).unwrap_or("on").into()]);
        }
        "emu_do" => {
            command.push("do".into());
            let steps = args.get("steps").and_then(Value::as_array).ok_or("steps must be an array")?;
            if steps.is_empty() { return Err("steps must not be empty".into()); }
            for step in steps { command.push(step.as_str().ok_or("steps must contain only strings")?.into()); }
            session_arg(args, &mut command)?;
        }
        "emu_status" | "emu_stop" => {
            command.push(if name == "emu_status" { "status" } else { "stop" }.into());
            session_arg(args, &mut command)?;
        }
        "emu_screenshot" => {
            let shot_name = arg_string(args, "name")?;
            if shot_name.is_empty() || shot_name.contains('/') || shot_name.contains('\\') || shot_name == "." || shot_name == ".." {
                return Err("name must be a simple filename stem".into());
            }
            command.push("do".into());
            command.push(format!("shot:{shot_name}"));
            session_arg(args, &mut command)?;
        }
        _ => return Err(format!("unknown tool {name}")),
    }
    cli(&command).await
}

async fn dispatch(message: Value) -> Option<Value> {
    let id = message.get("id").cloned();
    let method = message.get("method").and_then(Value::as_str).unwrap_or("");
    let params = message.get("params").cloned().unwrap_or_else(|| json!({}));
    let result = match method {
        "initialize" => Some(json!({"protocolVersion":"2025-03-26","capabilities":{"tools":{}},"serverInfo":{"name":"eink-qemu","version":env!("CARGO_PKG_VERSION")}})),
        "notifications/initialized" => return None,
        "ping" => Some(json!({})),
        "tools/list" => Some(json!({"tools":tools()})),
        "tools/call" => {
            let name = params.get("name").and_then(Value::as_str).unwrap_or("");
            let arguments = params.get("arguments").cloned().unwrap_or_else(|| json!({}));
            match call_tool(name, &arguments).await {
                Ok(text) => Some(json!({"content":[{"type":"text","text":text}]})),
                Err(error) => Some(json!({"content":[{"type":"text","text":error}],"isError":true})),
            }
        }
        _ => Some(json!({"error":{"code":-32601,"message":format!("method not found: {method}")}})),
    }?;
    let id = id?;
    if result.get("error").is_some() {
        Some(json!({"jsonrpc":"2.0","id":id,"error":result["error"]}))
    } else {
        Some(json!({"jsonrpc":"2.0","id":id,"result":result}))
    }
}

pub async fn serve() -> u8 {
    let stdin = tokio::io::stdin();
    let mut lines = BufReader::new(stdin).lines();
    let mut stdout = tokio::io::stdout();
    loop {
        let line = match lines.next_line().await {
            Ok(Some(line)) => line,
            Ok(None) => return 0,
            Err(error) => { eprintln!("MCP stdin error: {error}"); return EXIT_SETUP; }
        };
        let response = match serde_json::from_str::<Value>(&line) {
            Ok(message) => dispatch(message).await,
            Err(error) => Some(json!({"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":error.to_string()}})),
        };
        if let Some(response) = response {
            let mut encoded = match serde_json::to_vec(&response) { Ok(data) => data, Err(error) => { eprintln!("MCP encode error: {error}"); return EXIT_SETUP; } };
            encoded.push(b'\n');
            if let Err(error) = stdout.write_all(&encoded).await {
                eprintln!("MCP stdout error: {error}");
                return EXIT_SETUP;
            }
            if let Err(error) = stdout.flush().await { eprintln!("MCP stdout error: {error}"); return EXIT_SETUP; }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn screenshot_names_must_be_single_safe_filename_stems() {
        assert!(valid_shot_name("before-update_2.png"));
        for name in ["", "../bad", "sub/file", ".", ".."] { assert!(!valid_shot_name(name)); }
        assert!(!valid_shot_name(&format!("sub{}file", char::from(92))));
    }
}
