# Source Admission Checklist

A new data source may be added only if all of the following hold:

- [ ] It is reachable without bypassing access controls or paywalls.
- [ ] Its terms permit automated access at the intended rate.
- [ ] It declares an `access_status` from the allowed set.
- [ ] It records `source_url` and `retrieved_at` on every record.
- [ ] It fails gracefully, returning an empty list plus a recorded gap.
- [ ] It has at least one test fixture in `tests/`.
- [ ] It does not require a paid key to run the default pipeline.