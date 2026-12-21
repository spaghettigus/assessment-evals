//! Runs every case in `spec/test-vectors/grounding.json`.
#![allow(clippy::panic)]

use std::path::Path;

use grounding::{Limits, Source, Target, resolve, verify};
use serde_json::{Value, json};

fn load() -> Vec<Value> {
    let path =
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../spec/test-vectors/grounding.json");
    let text =
        std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("read {}: {e}", path.display()));
    let file: Value = serde_json::from_str(&text).unwrap_or_else(|e| panic!("parse vectors: {e}"));
    assert_eq!(file["module"], "grounding");
    match file["cases"].as_array() {
        Some(cases) if !cases.is_empty() => cases.clone(),
        _ => panic!("vector file has no cases"),
    }
}

fn text<'a>(input: &'a Value, key: &str) -> Result<&'a str, String> {
    input[key]
        .as_str()
        .ok_or_else(|| format!("missing string field `{key}`"))
}

fn limits(input: &Value) -> Result<Limits, String> {
    let mut limits = Limits::default();
    let Some(overrides) = input.get("limits").and_then(Value::as_object) else {
        return Ok(limits);
    };
    for (key, value) in overrides {
        let n = value
            .as_u64()
            .ok_or_else(|| format!("limit `{key}` is not a number"))? as usize;
        match key.as_str() {
            "max_words" => limits.max_words = n,
            "max_targets" => limits.max_targets = n,
            other => return Err(format!("unknown limit `{other}`")),
        }
    }
    Ok(limits)
}

fn run(case: &Value) -> Result<Value, String> {
    let op = case["op"].as_str().ok_or("case has no op")?;
    let input = &case["input"];
    let source_text = text(input, "source")?;
    let source = Source::new(source_text);
    match op {
        "verify" => Ok(match verify(&source, text(input, "quote")?) {
            None => json!({ "found": false }),
            Some(found) => json!({
                "found": true,
                "start": found.span.start,
                "end": found.span.end,
                "slice": found.slice,
                "matched_folded": found.span.matched_folded,
                "occurrences": found.occurrences,
            }),
        }),
        "resolve" => {
            let targets: Vec<Target> = input["targets"]
                .as_array()
                .ok_or("targets is not an array")?
                .iter()
                .map(|t| {
                    Ok(Target {
                        quote: text(t, "quote")?,
                        occurrence: t
                            .get("occurrence")
                            .map(|o| o.as_i64().ok_or("bad occurrence"))
                            .transpose()?,
                    })
                })
                .collect::<Result<_, String>>()?;
            let resolution = resolve(&source, &targets, &limits(input)?);
            let anchors: Vec<Value> = resolution
                .anchors
                .iter()
                .map(|a| {
                    json!({
                        "target": a.target,
                        "start": a.span.start,
                        "end": a.span.end,
                        "slice": a.slice,
                        "matched_folded": a.span.matched_folded,
                    })
                })
                .collect();
            let dropped: Vec<Value> = resolution
                .dropped
                .iter()
                .map(|d| json!({ "target": d.target, "reason": d.reason.as_str() }))
                .collect();
            Ok(json!({
                "content_hash": resolution.content_hash,
                "anchors": anchors,
                "dropped": dropped,
            }))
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
