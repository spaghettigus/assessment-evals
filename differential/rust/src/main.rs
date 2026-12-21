//! Runs a differential case file through the Rust implementations.
//!
//!     differential cases.json results.json
//!
//! The result for each case has the shape of the shared vectors' `expected`. A documented caller
//! error becomes `{"caller_error": true}`. A panic, or a case this driver cannot read, becomes
//! `{"crash": ...}`, which compare.py always reports. Stats is not implemented in Rust, so those
//! cases get no entry.

use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::Path;

use grounding::{Limits as ResolveLimits, Source, Target, resolve, verify};
use math_verify::{CheckResult, Claim, ClaimResult, Limits, Relation, check, verify_claim};
use serde_json::{Map, Value, json};

/// What a case can end in other than a result: the caller made a documented mistake, or the driver
/// could not read the case at all.
enum Failure {
    Caller,
    Unreadable(String),
}

type Outcome = Result<Value, Failure>;

fn unreadable(what: &str) -> Failure {
    Failure::Unreadable(what.to_owned())
}

fn text<'a>(input: &'a Value, key: &str) -> Result<&'a str, Failure> {
    input[key]
        .as_str()
        .ok_or_else(|| Failure::Unreadable(format!("missing string field `{key}`")))
}

/// Rust's limit fields are unsigned, so a negative, fractional or boolean limit cannot be built.
/// The spec calls each of them a caller error.
fn math_limits(input: &Value) -> Result<Limits, Failure> {
    let mut limits = Limits::default();
    let Some(overrides) = input.get("limits").and_then(Value::as_object) else {
        return Ok(limits);
    };
    for (key, value) in overrides {
        let n = value.as_u64().ok_or(Failure::Caller)?;
        let size = usize::try_from(n).map_err(|_| Failure::Caller)?;
        match key.as_str() {
            "max_input_chars" => limits.max_input_chars = size,
            "max_depth" => limits.max_depth = size,
            "max_exponent" => limits.max_exponent = n,
            "max_number_bits" => limits.max_number_bits = n,
            "max_variables" => limits.max_variables = size,
            "max_degree" => limits.max_degree = n,
            "max_terms" => limits.max_terms = size,
            other => return Err(Failure::Unreadable(format!("unknown limit `{other}`"))),
        }
    }
    Ok(limits)
}

fn status(name: &str, reason: Option<&str>) -> Value {
    match reason {
        Some(reason) => json!({ "status": name, "reason": reason }),
        None => json!({ "status": name }),
    }
}

fn run_math_verify(op: &str, input: &Value) -> Outcome {
    let limits = math_limits(input)?;
    let relation: Relation = text(input, "relation")?
        .parse()
        .map_err(|_| unreadable("unknown relation"))?;
    let given = text(input, "given")?;
    if op == "check" {
        let outcome =
            check(relation, given, text(input, "option")?, &limits).map_err(|_| Failure::Caller)?;
        return Ok(match outcome {
            CheckResult::Match => status("match", None),
            CheckResult::NoMatch(r) => status("no_match", Some(r.as_str())),
            CheckResult::Skipped(r) => status("skipped", Some(r.as_str())),
        });
    }
    let options = input["options"]
        .as_array()
        .ok_or_else(|| unreadable("options is not an array"))?
        .iter()
        .map(|o| o.as_str().map(str::to_owned))
        .collect::<Option<Vec<String>>>()
        .ok_or_else(|| unreadable("an option is not a string"))?;
    // A negative key is as much outside the options as a large one.
    let key = input["key"]
        .as_i64()
        .ok_or_else(|| unreadable("key is not an integer"))?;
    let key = usize::try_from(key).map_err(|_| Failure::Caller)?;
    let claim = Claim {
        stem: input.get("stem").and_then(Value::as_str),
        relation,
        given,
        options: &options,
        key,
    };
    let outcome = verify_claim(&claim, &limits).map_err(|_| Failure::Caller)?;
    Ok(match outcome {
        ClaimResult::Verified => status("verified", None),
        ClaimResult::Rejected(r) => status("rejected", Some(r.as_str())),
        ClaimResult::Skipped(r) => status("skipped", Some(r.as_str())),
    })
}

fn resolve_limits(input: &Value) -> Result<ResolveLimits, Failure> {
    let mut limits = ResolveLimits::default();
    if let Some(given) = input.get("limits") {
        let read = |key: &str, into: &mut usize| -> Result<(), Failure> {
            if let Some(v) = given.get(key) {
                let n = v
                    .as_u64()
                    .ok_or_else(|| unreadable("limit is not a count"))?;
                *into = usize::try_from(n).map_err(|_| unreadable("limit is too large"))?;
            }
            Ok(())
        };
        read("max_words", &mut limits.max_words)?;
        read("max_targets", &mut limits.max_targets)?;
    }
    Ok(limits)
}

fn run_grounding(op: &str, input: &Value) -> Outcome {
    let source = Source::new(text(input, "source")?);
    if op == "verify" {
        return Ok(match verify(&source, text(input, "quote")?) {
            None => json!({ "found": false }),
            Some(found) => json!({
                "found": true,
                "start": found.span.start,
                "end": found.span.end,
                "slice": found.slice,
                "matched_folded": found.span.matched_folded,
                "occurrences": found.occurrences,
            }),
        });
    }
    let targets = input["targets"]
        .as_array()
        .ok_or_else(|| unreadable("targets is not an array"))?
        .iter()
        .map(|t| {
            Ok(Target {
                quote: text(t, "quote")?,
                occurrence: t.get("occurrence").and_then(Value::as_i64),
            })
        })
        .collect::<Result<Vec<Target<'_>>, Failure>>()?;
    let resolution = resolve(&source, &targets, &resolve_limits(input)?);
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

fn run_case(case: &Value) -> Option<Value> {
    let op = case["op"].as_str().unwrap_or_default();
    let input = &case["input"];
    let outcome = match case["module"].as_str() {
        Some("math_verify") => run_math_verify(op, input),
        Some("grounding") => run_grounding(op, input),
        _ => return None,
    };
    Some(match outcome {
        Ok(result) => result,
        Err(Failure::Caller) => json!({ "caller_error": true }),
        Err(Failure::Unreadable(why)) => json!({ "crash": format!("driver: {why}") }),
    })
}

fn panic_message(payload: &(dyn std::any::Any + Send)) -> String {
    let message = payload
        .downcast_ref::<&str>()
        .map(|s| (*s).to_owned())
        .or_else(|| payload.downcast_ref::<String>().cloned())
        .unwrap_or_default();
    format!("panic: {message}").chars().take(200).collect()
}

fn main() -> Result<(), String> {
    let args: Vec<String> = std::env::args().collect();
    let (Some(cases_path), Some(out_path)) = (args.get(1), args.get(2)) else {
        return Err("usage: differential CASES RESULTS".to_owned());
    };
    let raw = std::fs::read_to_string(Path::new(cases_path)).map_err(|e| e.to_string())?;
    let cases: Vec<Value> = serde_json::from_str(&raw).map_err(|e| e.to_string())?;

    // A panic is caught and reported as a result, so the default message would only be noise.
    std::panic::set_hook(Box::new(|_| {}));
    let mut results = Map::new();
    for case in &cases {
        let id = case["id"].as_str().unwrap_or_default().to_owned();
        match catch_unwind(AssertUnwindSafe(|| run_case(case))) {
            Ok(Some(result)) => {
                results.insert(id, result);
            }
            Ok(None) => {}
            Err(payload) => {
                results.insert(id, json!({ "crash": panic_message(&*payload) }));
            }
        }
    }
    let text = serde_json::to_string(&Value::Object(results)).map_err(|e| e.to_string())?;
    std::fs::write(out_path, text).map_err(|e| e.to_string())
}
