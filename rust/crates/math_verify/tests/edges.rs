//! Behaviour the vectors cannot state: caller errors, and inputs sized to break an implementation
//! that recurses or computes before it checks.

use math_verify::{
    CallerError, CheckResult, Claim, Limit, Limits, MAX_DEPTH_CEILING, MAX_INPUT_CHARS_CEILING,
    Reason, Relation, check, verify_claim,
};

#[test]
fn a_parse_error_outranks_an_evaluation_error() {
    let result = check(Relation::Equivalent, "x", "1/x 2", &Limits::default());
    assert_eq!(result, Ok(CheckResult::Skipped(Reason::Unreadable)));
}

#[test]
fn the_alphabet_is_checked_before_parsing() {
    // `1/2k` would be ambiguous division if it were parsed, but `k` is not in the given.
    let result = check(Relation::Equivalent, "x", "1/2k", &Limits::default());
    assert_eq!(result, Ok(CheckResult::Skipped(Reason::Unreadable)));
}

#[test]
fn a_huge_exponent_on_a_unit_base_is_cheap() {
    let limits = Limits {
        max_exponent: u64::MAX,
        ..Limits::default()
    };
    assert_eq!(
        check(Relation::Value, "1", "(0-1)^18446744073709551615", &limits),
        Ok(CheckResult::NoMatch(Reason::DifferentValue))
    );
    assert_eq!(
        check(Relation::Value, "1", "1^18446744073709551615", &limits),
        Ok(CheckResult::Match)
    );
}

#[test]
fn a_huge_exponent_on_a_larger_base_hits_a_limit() {
    let limits = Limits {
        max_exponent: u64::MAX,
        ..Limits::default()
    };
    assert_eq!(
        check(Relation::Value, "1", "2^1000000000", &limits),
        Ok(CheckResult::Skipped(Reason::Limit(Limit::NumberBits)))
    );
}

#[test]
fn zero_over_a_positive_denominator_is_not_reduced() {
    assert_eq!(
        check(Relation::Reduced, "0", "0/5", &Limits::default()),
        Ok(CheckResult::NoMatch(Reason::NotReduced))
    );
}

#[test]
fn nesting_far_past_the_ceiling_is_skipped_and_does_not_overflow_the_stack() {
    let limits = Limits {
        max_depth: MAX_DEPTH_CEILING,
        max_input_chars: MAX_INPUT_CHARS_CEILING,
        ..Limits::default()
    };
    let nested = format!("{}1{}", "(".repeat(2000), ")".repeat(2000));
    assert_eq!(
        check(Relation::Value, "1", &nested, &limits),
        Ok(CheckResult::Skipped(Reason::Limit(Limit::Depth)))
    );
}

#[test]
fn a_limit_above_its_ceiling_is_a_caller_error() {
    let too_deep = Limits {
        max_depth: MAX_DEPTH_CEILING + 1,
        ..Limits::default()
    };
    let too_long = Limits {
        max_input_chars: MAX_INPUT_CHARS_CEILING + 1,
        ..Limits::default()
    };
    for limits in [too_deep, too_long] {
        assert!(matches!(
            check(Relation::Value, "1", "1", &limits),
            Err(CallerError::LimitAboveCeiling { .. })
        ));
        let options = ["1".to_owned()];
        let claim = Claim {
            stem: None,
            relation: Relation::Value,
            given: "1",
            options: &options,
            key: 0,
        };
        assert!(matches!(
            verify_claim(&claim, &limits),
            Err(CallerError::LimitAboveCeiling { .. })
        ));
    }
}

#[test]
fn a_power_is_refused_on_degree_before_it_is_computed() {
    let limits = Limits {
        max_exponent: u64::MAX,
        ..Limits::default()
    };
    assert_eq!(
        check(
            Relation::Equivalent,
            "x+y",
            "(x+y)^18446744073709551615",
            &limits
        ),
        Ok(CheckResult::Skipped(Reason::Limit(Limit::Degree)))
    );
}
