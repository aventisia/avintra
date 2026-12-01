use std::collections::HashSet;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine as _};
use sha2::{Digest, Sha256};
use tauri::{Manager, State};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};

const CALLBACK_PATHS: [&str; 2] = ["/", "/callback"];
const CALLBACK_TIMEOUT: Duration = Duration::from_secs(5);

/// Live state of the desktop sign-in hand-back attempt.
#[derive(Default)]
pub struct DesktopSignInState {
    attempt: Mutex<Option<Attempt>>,
    granted_origins: Mutex<HashSet<String>>,
}

struct Attempt {
    verifier: String,
    code: Arc<Mutex<Option<String>>>,
    task: tauri::async_runtime::JoinHandle<()>,
}

/// Loopback address and PKCE binding of one desktop sign-in attempt.
#[derive(serde::Serialize)]
pub struct DesktopSignInStart {
    pub port: u16,
    pub state: String,
    pub challenge: String,
}

/// Code delivered to the loopback listener, with the verifier the exchange needs.
#[derive(serde::Serialize)]
pub struct DesktopSignInDelivery {
    pub code: String,
    pub verifier: String,
}

/// Binds a loopback listener and returns the port, state and PKCE challenge for one attempt.
#[tauri::command]
pub async fn start_desktop_sign_in(
    state: State<'_, DesktopSignInState>,
    app_base_url: String,
) -> Result<DesktopSignInStart, String> {
    let return_url = returned_page_url(&app_base_url)?;
    let listener = TcpListener::bind("127.0.0.1:0")
        .await
        .map_err(|error| format!("Cannot open the local sign-in listener: {error}"))?;
    let port = listener
        .local_addr()
        .map_err(|error| format!("Cannot read the local sign-in port: {error}"))?
        .port();

    let state_value = random_url_safe(32)?;
    let verifier = random_url_safe(32)?;
    let challenge = code_challenge(&verifier);

    let code = Arc::new(Mutex::new(None));
    let expected_state = state_value.clone();
    let received_code = Arc::clone(&code);
    let task = tauri::async_runtime::spawn(async move {
        accept_one_delivery(listener, expected_state, received_code, return_url).await;
    });

    let previous = state
        .attempt
        .lock()
        .map_err(|_| "The desktop sign-in state is unavailable".to_string())?
        .replace(Attempt {
            verifier,
            code,
            task,
        });

    if let Some(previous) = previous {
        previous.task.abort();
    }

    Ok(DesktopSignInStart {
        port,
        state: state_value,
        challenge,
    })
}

/// Returns the delivered code once, or `None` while nothing has been delivered.
#[tauri::command]
pub fn get_desktop_sign_in_code(
    state: State<'_, DesktopSignInState>,
) -> Result<Option<DesktopSignInDelivery>, String> {
    let attempt = state
        .attempt
        .lock()
        .map_err(|_| "The desktop sign-in state is unavailable".to_string())?;
    let Some(attempt) = attempt.as_ref() else {
        return Ok(None);
    };

    let Some(code) = attempt
        .code
        .lock()
        .map_err(|_| "The desktop sign-in code is unavailable".to_string())?
        .take()
    else {
        return Ok(None);
    };

    Ok(Some(DesktopSignInDelivery {
        code,
        verifier: attempt.verifier.clone(),
    }))
}

/// Stops the loopback listener and forgets the attempt.
#[tauri::command]
pub fn cancel_desktop_sign_in(state: State<'_, DesktopSignInState>) -> Result<(), String> {
    let previous = state
        .attempt
        .lock()
        .map_err(|_| "The desktop sign-in state is unavailable".to_string())?
        .take();

    if let Some(previous) = previous {
        previous.task.abort();
    }

    Ok(())
}

/// Grants the desktop sign-in commands to the accepted service origin only.
#[tauri::command]
pub fn grant_desktop_sign_in_origin(
    app: tauri::AppHandle,
    state: State<'_, DesktopSignInState>,
    app_base_url: String,
) -> Result<(), String> {
    let origin = service_origin(&app_base_url)?;

    if state
        .granted_origins
        .lock()
        .map_err(|_| "The desktop sign-in state is unavailable".to_string())?
        .contains(&origin)
    {
        return Ok(());
    }

    app.add_capability(desktop_sign_in_capability(&origin))
        .map_err(|error| format!("Cannot grant desktop sign-in to this service: {error}"))?;

    state
        .granted_origins
        .lock()
        .map_err(|_| "The desktop sign-in state is unavailable".to_string())?
        .insert(origin);

    Ok(())
}

fn desktop_sign_in_capability(origin: &str) -> tauri::ipc::CapabilityBuilder {
    tauri::ipc::CapabilityBuilder::new(capability_identifier(origin))
        .window("main")
        .local(false)
        .remote(origin_url_pattern(origin))
        .permission("allow-start-desktop-sign-in")
        .permission("allow-get-desktop-sign-in-code")
        .permission("allow-cancel-desktop-sign-in")
        .permission("allow-get-user-metadata")
        .permission("core:event:allow-listen")
        .permission("core:event:allow-unlisten")
        .permission("core:window:allow-destroy")
        .permission_scoped(
            "opener:allow-open-url",
            vec![serde_json::json!({ "url": "https://*" })],
            Vec::<serde_json::Value>::new(),
        )
}

/// IMPORTANT NOTE: Windows reports only the origin to the ACL, with no path, so the grant must cover
/// the whole origin; a path-scoped pattern silently matches nothing there.
fn origin_url_pattern(origin: &str) -> String {
    format!("{origin}/*")
}

/// A capability identifier is limited to lowercase ASCII and hyphens, so the origin is hashed.
fn capability_identifier(origin: &str) -> String {
    let hash: String = Sha256::digest(origin.as_bytes())
        .iter()
        .take(8)
        .map(|byte| format!("{byte:02x}"))
        .collect();
    format!("desktop-sign-in-{hash}")
}

/// Accepts an HTTPS origin and nothing else, so a page cannot widen the grant with a path or query.
fn service_origin(app_base_url: &str) -> Result<String, String> {
    let url = reqwest::Url::parse(app_base_url)
        .map_err(|_| "The service address is not valid".to_string())?;

    let is_origin = url.scheme() == "https"
        && url.host().is_some()
        && url.username().is_empty()
        && url.password().is_none()
        && url.path() == "/"
        && url.query().is_none()
        && url.fragment().is_none();

    if !is_origin {
        return Err("The service address must be an HTTPS origin".to_string());
    }

    Ok(url.origin().ascii_serialization())
}

async fn accept_one_delivery(
    listener: TcpListener,
    expected_state: String,
    code: Arc<Mutex<Option<String>>>,
    return_url: String,
) {
    while let Ok((mut stream, _)) = listener.accept().await {
        let mut buffer = [0u8; 4096];
        let read = match tokio::time::timeout(CALLBACK_TIMEOUT, stream.read(&mut buffer)).await {
            Ok(Ok(read)) => read,
            _ => continue,
        };

        let request = String::from_utf8_lossy(&buffer[..read]);
        let Some((received_code, received_state)) = parse_callback(&request) else {
            let _ = respond(&mut stream, "400 Bad Request", denied_page()).await;
            continue;
        };

        if received_state != expected_state {
            let _ = respond(&mut stream, "400 Bad Request", denied_page()).await;
            continue;
        }

        match store_first_delivery(&code, received_code) {
            Some(true) => {
                let _ = redirect_to(&mut stream, &return_url).await;
                return;
            }
            Some(false) => {
                let _ = respond(&mut stream, "409 Conflict", denied_page()).await;
            }
            None => return,
        }
    }
}

/// Keeps the first delivered code; a later delivery never replaces it.
fn store_first_delivery(slot: &Mutex<Option<String>>, received_code: String) -> Option<bool> {
    let mut slot = slot.lock().ok()?;
    if slot.is_some() {
        return Some(false);
    }

    *slot = Some(received_code);
    Some(true)
}

fn parse_callback(request: &str) -> Option<(String, String)> {
    let request_line = request.lines().next()?;
    let mut parts = request_line.split_whitespace();
    if parts.next()? != "GET" {
        return None;
    }

    let target = parts.next()?;
    let (path, query) = target.split_once('?')?;
    if !CALLBACK_PATHS.contains(&path) {
        return None;
    }

    let mut code = None;
    let mut state = None;
    for pair in query.split('&') {
        let (key, value) = pair.split_once('=')?;
        match key {
            "code" => code = Some(value),
            "state" => state = Some(value),
            _ => {}
        }
    }

    let code = code?;
    let state = state?;
    if !is_url_safe(code) || !is_url_safe(state) {
        return None;
    }

    Some((code.to_string(), state.to_string()))
}

fn is_url_safe(value: &str) -> bool {
    !value.is_empty()
        && value
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

async fn respond(stream: &mut TcpStream, status: &str, body: &str) -> std::io::Result<()> {
    let response = format!(
        "HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    stream.write_all(response.as_bytes()).await?;
    stream.flush().await
}

async fn redirect_to(stream: &mut TcpStream, location: &str) -> std::io::Result<()> {
    let response = format!(
        "HTTP/1.1 303 See Other\r\nLocation: {location}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
    );
    stream.write_all(response.as_bytes()).await?;
    stream.flush().await
}

/// The branded service page the browser stays on after handing the sign-in back.
fn returned_page_url(app_base_url: &str) -> Result<String, String> {
    let mut url = reqwest::Url::parse(app_base_url)
        .map_err(|_| "The service address is not valid".to_string())?;
    if url.scheme() != "https" {
        return Err("The service address must use HTTPS".to_string());
    }

    url.set_path("/accounts/desktop/returned");
    url.set_query(None);
    url.set_fragment(None);
    Ok(url.to_string())
}

fn denied_page() -> &'static str {
    "<!doctype html><html><head><meta charset=\"utf-8\"><title>Avintra</title></head>\
     <body style=\"font-family:sans-serif;margin:3rem\"><h1>This sign-in link is not valid for this attempt.</h1></body></html>"
}

fn random_url_safe(bytes: usize) -> Result<String, String> {
    let mut buffer = vec![0u8; bytes];
    getrandom::getrandom(&mut buffer)
        .map_err(|_| "Cannot generate a random sign-in value".to_string())?;
    Ok(URL_SAFE_NO_PAD.encode(buffer))
}

fn code_challenge(verifier: &str) -> String {
    URL_SAFE_NO_PAD.encode(Sha256::digest(verifier.as_bytes()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pkce_challenge_matches_the_rfc7636_example() {
        let verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk";

        assert_eq!(
            code_challenge(verifier),
            "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        );
    }

    #[test]
    fn generated_pkce_values_have_the_expected_shape() {
        let verifier = random_url_safe(32).unwrap();
        let challenge = code_challenge(&verifier);

        assert_eq!(verifier.len(), 43);
        assert_eq!(challenge.len(), 43);
        assert!(is_url_safe(&verifier));
        assert!(is_url_safe(&challenge));
    }

    #[test]
    fn parses_a_callback_with_code_and_state() {
        let request = "GET /callback?code=abc123&state=xyz HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";

        assert_eq!(
            parse_callback(request),
            Some(("abc123".to_string(), "xyz".to_string()))
        );
    }

    #[test]
    fn rejects_a_callback_without_state() {
        let request = "GET /callback?code=abc123 HTTP/1.1\r\n\r\n";

        assert_eq!(parse_callback(request), None);
    }

    #[test]
    fn rejects_values_that_are_not_url_safe() {
        let request = "GET /callback?code=abc%2Fdef&state=xyz HTTP/1.1\r\n\r\n";

        assert_eq!(parse_callback(request), None);
    }

    #[test]
    fn rejects_other_paths_and_methods() {
        let other_path = "GET /other?code=abc123&state=xyz HTTP/1.1\r\n\r\n";
        let other_method = "POST /callback?code=abc123&state=xyz HTTP/1.1\r\n\r\n";

        assert_eq!(parse_callback(other_path), None);
        assert_eq!(parse_callback(other_method), None);
    }

    #[test]
    fn keeps_the_first_delivered_code() {
        let slot = Mutex::new(None);

        assert_eq!(store_first_delivery(&slot, "first".to_string()), Some(true));
        assert_eq!(
            store_first_delivery(&slot, "second".to_string()),
            Some(false)
        );
        assert_eq!(slot.lock().unwrap().as_deref(), Some("first"));
    }

    #[test]
    fn builds_the_returned_page_on_the_service_origin() {
        assert_eq!(
            returned_page_url("https://avintra.example").unwrap(),
            "https://avintra.example/accounts/desktop/returned"
        );
        assert_eq!(
            returned_page_url("https://avintra.example/").unwrap(),
            "https://avintra.example/accounts/desktop/returned"
        );
        assert!(returned_page_url("http://avintra.example").is_err());
    }

    #[test]
    fn accepts_only_an_https_origin() {
        assert_eq!(
            service_origin("https://avintra.example").unwrap(),
            "https://avintra.example"
        );
        assert_eq!(
            service_origin("https://avintra.example:8443").unwrap(),
            "https://avintra.example:8443"
        );

        assert!(service_origin("http://avintra.example").is_err());
        assert!(service_origin("https://avintra.example/accounts").is_err());
        assert!(service_origin("https://avintra.example?query=1").is_err());
        assert!(service_origin("https://user:pass@avintra.example").is_err());
        assert!(service_origin("not a url").is_err());
    }

    #[test]
    fn scopes_the_grant_to_the_service_origin() {
        assert_eq!(
            origin_url_pattern("https://avintra.example"),
            "https://avintra.example/*"
        );
        assert_eq!(
            origin_url_pattern("https://avintra.example:8443"),
            "https://avintra.example:8443/*"
        );

        // IMPORTANT NOTE: Windows sends only the origin to the ACL, so the bare origin must match too.
        let pattern: tauri::utils::acl::RemoteUrlPattern =
            origin_url_pattern("https://avintra.example")
                .parse()
                .unwrap();
        assert!(pattern.test(&"https://avintra.example".parse().unwrap()));
        assert!(pattern.test(
            &"https://avintra.example/accounts/desktop/sign-in"
                .parse()
                .unwrap()
        ));
        assert!(!pattern.test(
            &"https://self-hosted.example/accounts/desktop/sign-in"
                .parse()
                .unwrap()
        ));
    }

    #[test]
    fn builds_a_capability_identifier_from_the_origin() {
        let identifier = capability_identifier("https://avintra.example");

        assert!(identifier.starts_with("desktop-sign-in-"));
        assert_eq!(identifier.len(), "desktop-sign-in-".len() + 16);
        assert!(identifier
            .chars()
            .all(|character| character.is_ascii_alphanumeric() || character == '-'));
        assert_ne!(
            identifier,
            capability_identifier("https://self-hosted.example")
        );
    }

    async fn deliver(address: std::net::SocketAddr, request: &str) -> String {
        let mut stream = TcpStream::connect(address).await.unwrap();
        stream.write_all(request.as_bytes()).await.unwrap();
        let mut response = Vec::new();
        stream.read_to_end(&mut response).await.unwrap();
        String::from_utf8_lossy(&response).into_owned()
    }

    #[tokio::test]
    async fn listener_accepts_the_navigation_and_closes_after_the_first_delivery() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let code = Arc::new(Mutex::new(None));
        let task = tokio::spawn(accept_one_delivery(
            listener,
            "expected-state".to_string(),
            Arc::clone(&code),
            "https://avintra.example/accounts/desktop/returned".to_string(),
        ));

        let wrong_state = "GET /?code=one&state=wrong-state HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";
        let navigation = "GET /?code=one&state=expected-state HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";

        assert!(deliver(address, wrong_state)
            .await
            .starts_with("HTTP/1.1 400 Bad Request"));
        assert!(code.lock().unwrap().is_none());

        let accepted = deliver(address, navigation).await;
        assert!(accepted.starts_with("HTTP/1.1 303 See Other"), "{accepted}");
        assert!(
            accepted.contains("Location: https://avintra.example/accounts/desktop/returned"),
            "{accepted}"
        );
        task.await.unwrap();
        assert_eq!(code.lock().unwrap().as_deref(), Some("one"));
        assert!(TcpStream::connect(address).await.is_err());
    }

    #[tokio::test]
    async fn a_second_delivery_does_not_replace_the_first_code() {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let code = Arc::new(Mutex::new(Some("first".to_string())));
        let task = tokio::spawn(accept_one_delivery(
            listener,
            "expected-state".to_string(),
            Arc::clone(&code),
            "https://avintra.example/accounts/desktop/returned".to_string(),
        ));
        let second = "GET /?code=second&state=expected-state HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n";

        assert!(deliver(address, second)
            .await
            .starts_with("HTTP/1.1 409 Conflict"));
        assert_eq!(code.lock().unwrap().as_deref(), Some("first"));

        task.abort();
    }
}
