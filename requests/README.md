# Site requests

A file `requests/<name>.md` committed here asks for a new research site. The
workflow "Create a site" reads it, has the LLM set up the site, runs the first
scout and analysis, and publishes the site at `/sites/<name>/`. The request
file is removed once its site exists; the brief is kept in the site's folder.

The site-builder page writes this file for you. By hand it looks like this:

```
name: recsys-fairness
accept-public-terms: yes
---
Describe the research area here in your own words: what the site should follow,
the topics you already have in mind, what does not belong, and links to papers
you already know. Papers with a link become the site's first entries.
```

`accept-public-terms: yes` is required: every site is public, with its topics,
paper list and LLM-written analysis, and is listed in the shared knowledge net.
