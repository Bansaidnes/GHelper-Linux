# Documentation site sources

The pages of the G-Helper Linux documentation, one Markdown file per page. `nav.json` is the sidebar.
`build.py` renders everything to one `pages.json` (HTML, headings, search text) that the website loads.

    .venv/bin/pip install markdown pygments
    .venv/bin/python docs/site/build.py --out /path/to/site/src/docs/ghelper-linux/pages.json

## Writing a page

Every page starts with front matter:

    ---
    title: Fan curves
    description: One sentence, shown under the title and in search results.
    ---

- `##` and `###` headings make the page's "On this page" list. Don't use `#` (the title is the h1).
- Link other pages by their file, relative to this folder: `[GPU modes](features/gpu.md#eco)`.
- Callouts use GitHub's syntax: `> [!NOTE]`, `> [!TIP]`, `> [!WARNING]`, `> [!CAUTION]`.
- Fenced code blocks take a language: ```` ```bash ````, ```` ```json ````, ```` ```ini ````.
- Pictures live in `shots/` and are linked as `![Main window](shots/gu605cw-settings.png)`.
- Write what this code does, checked against the source. Say "untested on hardware" where it is.
