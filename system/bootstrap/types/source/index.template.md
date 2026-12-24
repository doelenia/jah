# Sources Catalog

Catalog of reusable reference material. Every file in `files/` must have an entry here, in the section of its context (personal first, then projects by slug).

**Protocol:** read `instance.yaml` in this directory, then `setup/types/source/README.md`

---

## example

### Files

#### Example — W-2 2025

- **id:** source.w2-minerva-2025
- **media_type:** pdf
- **source_type:** internal_file
- **path_or_url:** `files/example/2025/w2-minerva.pdf`
- **summary:** Minerva University W-2, Sep 25–Dec 31 2025
- **sensitivity:** high
- **tags:** tax, income, 2025
- **added:** YYYY-MM-DD

#### Example — Passport scan

- **id:** source.passport
- **media_type:** image
- **source_type:** internal_file
- **path_or_url:** `files/example/identity/passport.jpg`
- **summary:** Passport bio page
- **sensitivity:** high
- **tags:** identity
- **added:** YYYY-MM-DD

### External links

#### Example — IRS Substantial Presence Test

- **id:** source.irs-spt
- **media_type:** other
- **source_type:** external_url
- **path_or_url:** `https://www.irs.gov/individuals/international-taxpayers/substantial-presence-test`
- **summary:** IRS guidance on Substantial Presence Test
- **sensitivity:** low
- **tags:** tax, irs, residency
- **added:** YYYY-MM-DD
