// Texts for the reader's dev page and tests, beside the page fixtures of
// `src/markdown/fixtures/`.

/** A document (Jah's writing): no frontmatter, a table, relative links. */
export const contextDocument = `# Demo

A small project for Jah's tests: one page of notes, an outline interface, two tasks, one workflow and one session.

## Goals

- Walk the interface end to end on test data.
- Keep every page in the principal's own words; see [the notes](jah:page.demo-notes) and [the outline block](jah:page.demo-notes#^d1a2).

## State

| Part | Where | Status |
|------|-------|--------|
| Notes | [demo-notes.md](../../items/pages/demo-notes.md) | written |
| Tasks | \`items.yaml\` | two open |
| Session | [the walk](jah:session.demo.2026-12-22-001) | in progress |

> A plain quote, as Jah writes them in documents.

\`\`\`yaml
id: project.demo
type: project
\`\`\`

Not in Jah: [a missing id](jah:context.nowhere). Written as an address: <jah:project.demo>.
`

/** Links and images that must never become live. */
export const hostileDocument = `# Hostile

[script](javascript:alert(1)) [mixed case](JaVaScRiPt:alert(1)) [entity](javascript&#58;alert(1))
[data](data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==) [vb](vbscript:msgbox(1)) [file](file:///etc/passwd)
[absolute](/api/current) [protocol-relative](//evil.example/x) [climb](../../../../outside.md)
<javascript:alert(1)> <https://example.com/ok>

![img](javascript:alert(1)) ![svg data](data:image/svg+xml;base64,PHN2Zz48L3N2Zz4=) ![remote](https://example.com/a.png)

<script>alert(1)</script>
<img src=x onerror=alert(1)>
[jah with quote](jah:page.x"onmouseover="alert(1))
`
