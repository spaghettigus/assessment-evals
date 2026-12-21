# ed_eval (Dart)

Dart implementation of the `grounding` and `stats` modules. The specs and test vectors are in `../spec/`.
Dart does not implement `math_verify`.

```
dart pub get
dart format --output=none --set-exit-if-changed .
dart analyze --fatal-infos
dart test
```

`test/vectors_test.dart` runs every case in `../spec/test-vectors/grounding.json` and `stats.json`.
