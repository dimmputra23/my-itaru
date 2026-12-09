//! Setiap rute edge harus tercantum di contracts/openapi/security-edge.yaml, dan sebaliknya.

use std::collections::BTreeSet;

const SOURCES: &[&str] = &[
    include_str!("../src/lib.rs"),
    include_str!("../src/auth.rs"),
    include_str!("../src/rbac.rs"),
    include_str!("../src/audit.rs"),
    include_str!("../src/documents.rs"),
    include_str!("../src/gateway.rs"),
    include_str!("../src/portal.rs"),
    include_str!("../src/users.rs"),
];
const CONTRACT: &str = include_str!("../../../contracts/openapi/security-edge.yaml");
/// Diteruskan ke core-api; kontraknya core-api.json.
const PROXY: &str = "/api/{*rest}";

fn routes() -> BTreeSet<String> {
    let mut out = BTreeSet::new();
    for src in SOURCES {
        for part in src.split(".route(").skip(1) {
            let rest = part.trim_start();
            if let Some(stripped) = rest.strip_prefix('"') {
                let path = &stripped[..stripped.find('"').expect("string rute tertutup")];
                if path != PROXY {
                    out.insert(path.to_owned());
                }
            }
        }
    }
    out
}

fn contract_paths() -> BTreeSet<String> {
    let body = CONTRACT.split("\npaths:\n").nth(1).expect("bagian paths");
    body.lines()
        .filter_map(|l| l.strip_prefix("  /"))
        .map(|l| format!("/{}", l.trim_end().trim_end_matches(':')))
        .collect()
}

#[test]
fn edge_routes_match_contract() {
    let routes = routes();
    assert!(routes.len() >= 10, "parser rute gagal: {routes:?}");
    assert_eq!(routes, contract_paths());
}
