//! Properties that example vectors cannot cover well: self-equivalence, reordering, and that no
//! input makes the reader panic.

use math_verify::{CheckResult, Limits, Relation, check};
use proptest::prelude::*;

const RELATIONS: [Relation; 5] = [
    Relation::Value,
    Relation::Equivalent,
    Relation::Reduced,
    Relation::Factored,
    Relation::Solution,
];

type Term = (bool, u8, u8, u8);

/// One signed term such as `-3x^2y`: a sign, a coefficient from 1 to 9, and exponents of x and y.
fn term() -> impl Strategy<Value = Term> {
    (any::<bool>(), 1u8..10, 0u8..4, 0u8..4)
}

fn render((negative, coefficient, x, y): Term) -> String {
    let sign = if negative { "-" } else { "+" };
    let mut text = format!(" {sign} {coefficient}");
    if x > 0 {
        text.push_str(&format!("x^{x}"));
    }
    if y > 0 {
        text.push_str(&format!("y^{y}"));
    }
    text
}

fn expression(terms: &[Term]) -> String {
    terms.iter().copied().map(render).collect()
}

proptest! {
    #[test]
    fn expression_is_equivalent_to_itself(terms in prop::collection::vec(term(), 1..6)) {
        let text = expression(&terms);
        let result = check(Relation::Equivalent, &text, &text, &Limits::default());
        prop_assert_eq!(result, Ok(CheckResult::Match));
    }

    #[test]
    fn reordering_terms_keeps_the_polynomial(terms in prop::collection::vec(term(), 1..6)) {
        let mut reversed = terms.clone();
        reversed.reverse();
        let result = check(
            Relation::Equivalent,
            &expression(&terms),
            &expression(&reversed),
            &Limits::default(),
        );
        prop_assert_eq!(result, Ok(CheckResult::Match));
    }

    #[test]
    fn product_of_binomials_equals_its_expansion(
        a in 1i32..9, b in 0i32..9, c in 1i32..9, d in 0i32..9,
    ) {
        let product = format!("({a}x + {b})({c}x + {d})");
        let expanded = format!("{}x^2 + {}x + {}", a * c, a * d + b * c, b * d);
        let result = check(Relation::Equivalent, &product, &expanded, &Limits::default());
        prop_assert_eq!(result, Ok(CheckResult::Match));
    }

    #[test]
    fn reading_ascii_noise_never_panics(
        given in "[0-9a-z+*/^()=., ±-]{0,40}",
        option in "[0-9a-z+*/^()=., ±-]{0,40}",
    ) {
        for relation in RELATIONS {
            let _ = check(relation, &given, &option, &Limits::default());
        }
    }

    #[test]
    fn reading_arbitrary_unicode_never_panics(given in "\\PC{0,40}", option in "\\PC{0,40}") {
        for relation in RELATIONS {
            let _ = check(relation, &given, &option, &Limits::default());
        }
    }
}
