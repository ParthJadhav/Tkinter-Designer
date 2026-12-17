# Figma REST API

Tkinter Designer uses [personal access tokens](https://developers.figma.com/docs/rest-api/personal-access-tokens/) with the [`file_content:read` scope](https://developers.figma.com/docs/rest-api/scopes/). Only API calls to `api.figma.com` receive the `X-Figma-Token` header.

- [GET /v1/files/:key](https://developers.figma.com/docs/rest-api/file-endpoints/#get-file) returns the document and version. When given a selection, the client passes `ids` and filters the response to the requested subtree.
- [GET /v1/images/:key](https://developers.figma.com/docs/rest-api/file-endpoints/#get-images) renders the required layers as PNGs at the same version. The client groups up to 100 IDs per request and splits long query strings. Each returned URL is downloaded separately.
- A null image means Figma could not render that layer. Unsupported artwork falls back to a black rectangle. Missing required images stop generation and preserve the previous build.

See [node types](https://developers.figma.com/docs/rest-api/file-node-types/) and [rate limits](https://developers.figma.com/docs/rest-api/rate-limits/). Report integration bugs in [GitHub Issues](https://github.com/ParthJadhav/Tkinter-Designer/issues/new/choose). Contact [Figma Support](https://help.figma.com/hc/en-us/requests/new) for account or plan questions.
