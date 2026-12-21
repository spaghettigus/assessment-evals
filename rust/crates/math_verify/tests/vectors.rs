//! Runs every case in `spec/test-vectors/math_verify.json`.
#![allow(clippy::panic)]

use std::path::Path;

use math_verify::{CheckResult, Claim, ClaimResult, Limits, Reason, Relation, check, verify_claim};
use serde_json::{Map, Value, json};

fn load() -> Vec<Value> {
    let path =
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../spec/test-vectors/math_verify.json");
    let text =
        std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("read {}: {e}", path.display()));
    let file: Value = serde_json::from_str(&text).unwrap_or_else(|e| panic!("parse vectors: {e}"));
    assert_eq!(file["module"], "math_verify");
    match file["cases"].as_array() {
        Some(cases) if !cases.is_empty() => cases.clone(),
        _ => panic!("vector file has no cases"),
    }
}

fn text<'a>(input: &'a Value, key: &str) -> &'a str {
    input[key]
        .as_str()
        .unwrap_or_else(|| panic!("missing string field `{key}`"))
}

fn limits(input: &Value) -> Limits {
    let mut limits = Limits::default();
    let Some(overrides) = input.get("limits").and_then(Value::as_object) else {
        return limits;
    };
    for (key, value) in overrides {
        let n = value
            .as_u64()
            .unwrap_or_else(|| panic!("limit `{key}` is not a number"));
        match key.as_str() {
            "max_input_chars" => limits.max_input_chars = n as usize,
            "max_depth" => limits.max_depth = n as usize,
            "max_exponent" => limits.max_exponent = n,
            "max_number_bits" => limits.max_number_bits = n,
            "max_variables" => limits.max_variables = n as usize,
            "max_degree" => limits.max_degree = n,
            "max_terms" => limits.max_terms = n as usize,
            other => panic!("unknown limit `{other}`"),
        }
    }
    limits
}

fn status(status: &str, reason: Option<Reason>) -> Value {
    let mut object = Map::new();
    object.insert("status".into(), json!(status));
    if let Some(reason) = reason {
        object.insert("reason".into(), json!(reason.as_str()));
    }
    Value::Object(object)
}

fn run(case: &Value) -> Result<Value, String> {
    let op = case["op"].as_str().ok_or("case has no op")?;
    let input = &case["input"];
    let limits = limits(input);
    let relation: Relation = text(input, "relation")
        .parse()
        .map_err(|e| format!("{e}"))?;
    match op {
        "check" => Ok(
            match check(
                relation,
                text(input, "given"),
                text(input, "option"),
                &limits,
            )
            .map_err(|e| e.to_string())?
            {
                CheckResult::Match => status("match", None),
                CheckResult::NoMatch(r) => status("no_match", Some(r)),
                CheckResult::Skipped(r) => status("skipped", Some(r)),
            },
        ),
        "verify_claim" => {
            let options: Vec<String> = input["options"]
                .as_array()
                .ok_or("options is not an array")?
                .iter()
                .map(|o| {
                    o.as_str()
                        .map(str::to_owned)
                        .ok_or("option is not a string")
                })
                .collect::<Result<_, _>>()?;
            let claim = Claim {
                stem: input.get("stem").and_then(Value::as_str),
                relation,
                given: text(input, "given"),
                options: &options,
                key: input["key"].as_u64().ok_or("key is not a number")? as usize,
            };
            Ok(
                match verify_claim(&claim, &limits).map_err(|e| e.to_string())? {
                    ClaimResult::Verified => status("verified", None),
                    ClaimResult::Rejected(r) => status("rejected", Some(r)),
                    ClaimResult::Skipped(r) => status("skipped", Some(r)),
                },
            )
        }
        other => Err(format!("unknown op `{other}`")),
    }
}

#[test]
fn every_vector_passes() {
    let mut failures = Vec::new();
    let cases = load();
    for case in &cases {
        let id = case["id"].as_str().unwrap_or("<no id>");
        match run(case) {
            Ok(actual) if actual == case["expected"] => {}
            Ok(actual) => {
                failures.push(format!("{id}: expected {}, got {actual}", case["expected"]))
            }
            Err(message) => failures.push(format!("{id}: {message}")),
        }
    }
    assert!(
        failures.is_empty(),
        "{} of {} cases failed:\n{}",
        failures.len(),
        cases.len(),
        failures.join("\n")
    );
}
