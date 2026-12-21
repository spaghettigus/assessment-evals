# math_verify

Checks the answer key of a computed multiple-choice question exactly, with no computer algebra system.

A question writer, human or model, states a claim beside the question: a relation and a `given` expression. This
module says whether the option marked correct satisfies the claim and whether any other option also does. A wrong
key and a second correct option are the two defects that make a computed question unfair, and both can be decided
by arithmetic on rational numbers and polynomials.

The module has one rule above the others: **a string it cannot read is skipped, never marked wrong.** Words, units,
roots and anything past a limit produce `skipped` with a reason, and the caller keeps the question for a person to
check. Only a parsed, decisive disagreement produces `rejected`.

## Expressions

```
expr     := term (('+' | '-') term)*
term     := unary (('*' | '/') unary | unary)*        juxtaposition is multiplication
unary    := ('-' | '+') unary | power
power    := atom ('^' digits)?
atom     := number | variable | '(' expr ')'
number   := digits ('.' digits)?
variable := one lowercase ASCII letter
```

- Spaces between tokens are ignored. Any other character makes the string `unreadable`.
- A decimal is an exact rational: `0.25` is `1/4`.
- Juxtaposition multiplies: `2x`, `xy`, `3(x+1)`, `(x+1)(x-1)`. A number may not follow a number, a variable or a
  closing parenthesis directly (`2 3`, `x2` and `(x)2` are `unreadable`).
- `^` binds tighter than unary minus, so `-x^2` is `-(x^2)`. The exponent is a non-negative integer literal.
- **Division.** The divisor is the single `unary` after `/`. It must evaluate to a constant: a divisor that still
  has a variable after evaluation is `division_by_variable`, and a zero divisor is `division_by_zero`, so `1/(x-x)`
  is a division by zero. If the divisor is followed by a juxtaposed factor, the string is `ambiguous_division`:
  `1/2x` could mean `(1/2)x` or `1/(2x)`, and the module does not guess. `(1/2)x` and `x/2` are fine.
- Parentheses only group. Sums and products are evaluated left to right, so `a + b + c` is `(a + b) + c`.
- A sum, a product or a run of signs is flat however long it is, and only parentheses nest. An implementation
  must not use a stack frame for each term or each sign.

An expression evaluates to a polynomial in at most three variables with rational coefficients, held exactly. A
polynomial with no variables is a number.

**The given sets the alphabet.** An option that contains a letter `given` does not contain is `unreadable`. With
one-letter variables the word `two` is otherwise a product of three variables, and this rule is what keeps words
and units (`twelve`, `12 cm`) from being read as algebra and marked wrong.

**Reading order.** `given` is read in full first, and if it cannot be read the result is `skipped` with its
reason and the option is not looked at. The option is read next. The relation's own conditions, such as
`not_numeric`, are applied only when both strings have been read. A string is read in five steps:

1. length (`limit:input_chars`);
2. characters: anything but digits, lowercase ASCII letters, the space character U+0020, and `+ - * / ^ ( ) .` is
   `unreadable` (a tab or a line break is not a space);
3. letters: for `given`, more than `max_variables` distinct letters is `limit:variables`, and for an option, a
   letter that `given` does not contain is `unreadable`;
4. parsing (`unreadable`, `ambiguous_division`, `limit:depth`, `limit:exponent`);
5. evaluation (`division_by_variable`, `division_by_zero`, `limit:number_bits`, `limit:degree`, `limit:terms`).

An earlier step always decides before a later one. When a string has two faults in the same step, either reason
may be reported, and the vectors use no such string. The status never depends on that choice.

Step 3 counts letters as written, so `x - x` has one variable for this purpose. For the `solution` relation
`given` is the whole equation, both of its sides count together, and both are parsed before either is evaluated.

## Limits

| Limit | Key in `limits` | Default | Reason reported |
|---|---|---|---|
| Length of any input string, in code points | `max_input_chars` | 256 | `limit:input_chars` |
| Parenthesis nesting depth | `max_depth` | 32 | `limit:depth` |
| Exponent | `max_exponent` | 32 | `limit:exponent` |
| Bit length of any numerator or denominator | `max_number_bits` | 256 | `limit:number_bits` |
| Distinct letters in `given` | `max_variables` | 3 | `limit:variables` |
| Total degree of any polynomial | `max_degree` | 16 | `limit:degree` |
| Terms in any polynomial | `max_terms` | 128 | `limit:terms` |

A caller may pass any subset of the keys; the rest keep their defaults. Every limit is a non-negative integer
(a boolean or a number with a fraction is not one),
`max_input_chars` may be at most 4096 and `max_depth` at most 100. A value outside those ranges is a caller error
and not a result. The two ceilings exist because a recursive parser uses the call stack for nesting, and a
ceiling in the spec is one every implementation can meet.

The limits exist because the input is untrusted: `(x+y+z)^9999` is a short string that asks for a very large
computation. The three limits on values (`number_bits`, `degree`, `terms`) are checked on the value of every
sub-expression: each number, each variable, each partial sum, each partial product or quotient, and each power.
The first term of a sum is a sub-expression and is checked like the rest. The value zero is the number `0/1`: it
has no terms, degree 0, and a denominator one bit long. The work inside one multiplication is not checked
separately, so a verdict does not depend on how an implementation multiplies. A power is refused on degree before
it is computed, because the degree of the result is the base's degree times the exponent, and its other limits
are checked on the finished value.

## Relations

`check(relation, given, option)` returns `match`, `no_match` or `skipped`, with a reason for the last two.

**`value`.** Both sides must be numbers (`not_numeric` otherwise). They match when they are equal.

**`equivalent`.** They match when they are the same polynomial. `(a-b)^2` matches `a^2 - 2ab + b^2`.

**`reduced`.** Both sides must be numbers (`not_numeric` otherwise). The option matches when it has the same
value and is written in lowest terms: after removing spaces it is `-?digits`, or `-?digits/digits` with a
denominator greater than 1 whose greatest common divisor with the numerator is 1. Leading zeros do not change the
form. An option with the right value in another form is `no_match` with reason `not_reduced`, so `6/8` is a fair
wrong answer to a question that asks for `3/4` in simplest form. An option with another value is `no_match`
(`different_value`) whatever its form.

**`factored`.** The option matches when it is the same polynomial as `given` and is completely factored. Its
factors are listed from the parsed expression, not from its characters:

1. If the expression is a product, its operands are taken in order, and an operand that is itself a product is
   replaced by its own operands. Juxtaposition and `*` are the same operation. An expression that is not a
   product is a single operand.
2. A sign is ignored wherever it stands over an operand or over a product, because the sign belongs to the value,
   which is compared separately. `-(2(x+1))` has the operands `2` and `x+1`.
3. If the first operand is a number literal it is the leading constant and is set aside.
4. A power contributes its base, so `(x+1)^2` contributes `x+1`. The base is read by these same rules: a base
   that is a product contributes its operands, so `(x(x+1))^2` contributes `x` and `x+1`, and a base that is a
   power contributes that power's base, so `(x^2)^2` contributes `x`.
5. A chain that contains a division, such as `(x+1)/1*(x-1)`, has no factor list: the whole chain is one factor
   that cannot be decided. A quotient in parentheses that stands as one operand, as in `((x+1)/1)(x-1)`, cannot
   be decided either, and the operands beside it are still classified.

Each remaining factor is then classified by the first rule that applies:

1. it is a constant, or it has a non-integer coefficient: `cannot_decide_factor`;
2. its coefficients share a divisor above 1: reducible, because the divisor can be factored out;
3. its total degree is 1: irreducible;
4. it has one variable and degree 2: reducible when the discriminant `b² − 4ac` is a perfect square, and
   irreducible when it is not (a negative discriminant is not a perfect square);
5. anything else (degree 3 or more, or degree 2 in more than one variable): `cannot_decide_factor`.

If the polynomials differ the result is `no_match` (`different_value`) whatever the form. If they are equal and any
factor is reducible the result is `no_match` (`not_fully_factored`). If they are equal, no factor is reducible and
some factor cannot be decided, the result is `skipped`. Otherwise it is `match`. A correct product written in an
unusual way, such as `x*2`, is therefore skipped and is never marked wrong.

**`solution`.** `given` is an equation, `left = right`, with exactly one `=`. Any other number of `=` is
`not_an_equation`, which is a parsing fault of `given` and so comes after its length, characters and letters. The
option names values and is checked by substitution. Nothing is solved. The option is read as alternatives
separated by the word `or`. Each alternative is one or more assignments separated by `,` or the word `and`. An
assignment is `variable = number`, `variable = ±number`, or a bare `number` or `±number`. A number here is any
expression that evaluates to a constant. `or` and `and` are separators only as whole words, which means not next
to another letter. The character `±` (U+00B1) is read only here, and only at the start of a value.

The option is read in this order, and the first failure decides:

1. The separators (`or`, `and`, `=`, `,`, `±`) are replaced by spaces, and steps 1 to 3 of the reading order are
   applied to what remains. The length is that of the option as written.
2. The option is split into its assignments. An assignment with an empty side, more than one `=`, or a name that
   is not exactly one letter is `unreadable`.
3. Each value is parsed and evaluated in order of appearance. A value that contains a variable is `not_numeric`.
4. Every alternative must assign each variable of the equation exactly once and no other variable. A bare value
   stands for the equation's variable when it has exactly one. Anything else is `incomplete_assignment`.
5. Each alternative is substituted, and the option matches when every one makes `left − right` exactly zero. It is
   `no_match` (`different_value`) when any does not.

The equation's variables in step 4 are those of the polynomial `left − right` after simplification, so `x = x`
has none and every option to it is `incomplete_assignment`. That difference is formed when `given` is read, and
it is a value like any other: the value limits apply to it, and a failure there is a failure to read `given`. A `±` expands its alternative into two, and several
expand into every combination of signs. Substitution is exact and no limit applies to it, because the limits
already applied to the equation and to each value bound the work. An option's *solution count* is the number of
distinct alternatives after expansion, so `x = ±0` counts once.

## Operations

### `check`

Input: `{ "relation": string, "given": string, "option": string, "limits": {} }` (`limits` optional).

Expected: `{ "status": "match" }`, or `{ "status": "no_match" | "skipped", "reason": string }`.

### `verify_claim`

Input:

```json
{ "stem": "…", "relation": "…", "given": "…", "options": ["…"], "key": 0, "limits": {} }
```

`stem` and `limits` are optional. `key` is the index of the option marked correct, and an index outside `options`
is a caller error and not a result. `stem` is searched and never parsed, so no limit applies to it.

1. If `stem` is present and `given` does not occur in it after removing all whitespace from both, the result is
   `skipped` (`given_not_in_stem`). The claim must be about the question that is asked: without this rule a writer
   could attach a true claim about some other expression and have it certified. Whitespace here is U+0009, U+000A,
   U+000D, U+0020, U+00A0, U+2002 to U+200A, U+202F and U+3000, and no other character.
2. Check the key. If it is `no_match`, the result is `rejected` (`key_does_not_match`).
3. Check every other option. If one is `match`, the result is `rejected` (`second_correct_option`). The exception
   is the `solution` relation: an option that satisfies the equation but has a smaller solution count than the key
   is an incomplete answer and not a second correct one (`x = 3` beside the key `x = ±3`). The exception needs a
   key that matched; when the key was skipped, a matching option is a second correct one.
4. If nothing was rejected and the key or any other option was `skipped`, the result is `skipped`, with reason
   `key_skipped` or `option_skipped`.
5. Otherwise the result is `verified`.

A decisive disagreement outranks an unreadable string: steps 2 and 3 are applied to every option before step 4.

Expected: `{ "status": "verified" }`, or `{ "status": "rejected" | "skipped", "reason": string }`.

## Reasons

`unreadable`, `ambiguous_division`, `division_by_variable`, `division_by_zero`, `not_numeric`, `not_an_equation`,
`incomplete_assignment`, `different_value`, `not_reduced`, `not_fully_factored`, `cannot_decide_factor`,
`given_not_in_stem`, `key_does_not_match`, `second_correct_option`, `key_skipped`, `option_skipped`, and the seven
`limit:` reasons above. The reading order says which reason is reported when more than one applies.

## Out of scope

Roots, radicals, trigonometric and logarithmic functions, inequalities, units, mixed numbers, scientific notation,
factoring polynomials of degree 3 or more, and solving equations. Each of these is reported as `skipped`, which
keeps the module small enough to audit and means its `rejected` verdicts can be trusted.
