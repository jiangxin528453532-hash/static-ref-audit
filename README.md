# Static Ref Audit

Offline CLI for checking local HTML/CSS references before deploying a static
website or browser game. A frequent problem on macOS/Windows is that an asset
filename differs only in capitalization from the reference: the local preview
works but a case-sensitive deployment fails. This tool checks the actual spelling
of every path segment, not just whether the file opens locally.

Uses Python 3.10+ and its standard library. No dependencies, network requests,
source execution, file edits, or telemetry.

## Quick start

```sh
python3 static_ref_audit.py examples/site
python3 static_ref_audit.py ./dist
python3 static_ref_audit.py ./dist --format json > audit.json
python3 static_ref_audit.py ./dist --exclude-dir fixtures --exclude-dir vendor
```

On Windows, use `python` or `py -3` if `python3` is unavailable.
Run against the actual deployed static output folder, not the unbuilt source
tree. Root-relative URLs use that folder as the website root.

The included example should produce:

```text
files=2 references=3 skipped=0 issues=0
```

## Checks

- UTF-8 `.html`, `.htm` and `.css` files under the project root.
- Common HTML links and assets: anchors, links, images, scripts, video
  posters, audio, source/track elements, frames, objects, embeds and input images.
- Ordinary CSS `url(...)` and single-line/quoted `@import` references,
  including CSS in HTML style attributes and style elements.
- Relative and root-relative paths, percent-decoded UTF-8 paths, and URLs
  with query strings/fragments; queries/fragments are not included in findings.
- Missing paths, casing mismatches, escaping paths or symlinks, unreadable
  source files, and asset references that point to directories.
- Directory destinations are allowed for navigational HTML links/frames;
  their server-side index or route is not verified.

Exit status: **0** no detected problems, **1** one or more findings,
**2** invalid command/root. Text output identifies source and line. JSON
is suitable for CI review. The report counts files, checked references,
skipped references/sources and findings. A case mismatch is reported at the
first mismatching component. A passing report is not complete deployment QA.

## Scope and privacy

This is a static best-effort check. It does not execute JavaScript, understand
framework routing or bundlers, verify remote assets, parse WXML/Vue/React
templates, verify anchor fragments, or infer dynamic references.
CSS escapes, template expressions and external/scheme URLs are skipped.
HTML documents using `<base href>` are skipped for reference checks, and
`srcset` attributes are counted as skipped rather than parsed incorrectly.
Line numbers are approximate for multi-line HTML tags/inline CSS.
Directory symlinks are not traversed and source symlinks are skipped.
This is not a security scanner and should be pointed only at an authorized
local project. Untrusted files may be large or malformed; it is not a sandbox.

No actual user projects, logs, credentials or personal information are included.
Output may contain local relative file paths. Review before sharing a report
as it may expose private filenames or sensitive data embedded in paths.

## Development

```sh
python3 -m unittest discover -s tests -v
```

The examples/tests use only synthetic fixtures. A GitHub Actions workflow is
provided for Python 3.10/3.12 on Linux, macOS and Windows; local verification
does not imply that remote CI has passed.

## 中文说明

发布静态网站和小游戏前，检查 HTML/CSS 引用的本地图片、样式表、脚本等
是否真的存在，尤其是开发者在 Mac/Windows 上可能忽略的文件名大小写问题。
建议先完成构建，再检查实际发布的目录：

```sh
python3 static_ref_audit.py ./dist
```

- 不联网、不执行项目代码、不接触账户或上传文件。
- 扫描 UTF-8 HTML/CSS，检查相对路径、根路径、大小写、缺失、
  越界链接及部分异常源码。
- 支持文本/JSON 输出，便于 CI。退出码 0 表示未发现问题，
  1 表示发现问题，2 表示参数或目录错误。
- 不解析前端动态路由、框架模板、WXML、JavaScript、CSS 转义或
  `srcset`。带 `<base href>` 的 HTML 文件引用会跳过。
  通过检查不代表页面在真机或线上已验证。
- 报告可能含本地相对路径；请人工确认后再分享。

MIT 许可证；详见 [LICENSE](LICENSE)。
