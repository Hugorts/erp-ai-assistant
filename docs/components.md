# Provenance and third-party components

The 2026 academic prototype informed the interaction contract and history code. This edition uses newly prepared fictional records, concise illustrative manuals and original interface artwork. The screenshots and recordings show synthetic demo data only, including a real training instance of Odoo in the Full profile. No third-party manuals, fonts, model weights, client datasets, visual references or original Git history are bundled. Odoo Community runs in a separate pinned image for Full. No upstream binaries are distributed by this tree; branding denotes interoperability only.

**License.** Application code in this repository is licensed under the [MIT License](../LICENSE). The standalone Odoo 19 Community reader add-on (`odoo_demo/addons/erp_analyst_reader`) is licensed under `LGPL-3`. Third-party dependencies retain their own licenses listed below.

## Dependencies

[Runtime lock](../requirements.txt) · [Test lock](../requirements-dev.txt). The table records the pinned PyPI releases and their package metadata. Links point to the projects; read each distribution's notices and the licenses for bundled native libraries before redistributing wheels or images. These are dependencies to obtain, not vendored source files.

| Package | Scope | Metadata |
|---|---|---|
| [annotated-doc 0.0.7](https://pypi.org/project/annotated-doc/0.0.7/) | Runtime | MIT |
| [annotated-types 0.8.0](https://pypi.org/project/annotated-types/0.8.0/) | Runtime | MIT |
| [anyio 4.16.0](https://pypi.org/project/anyio/4.16.0/) | Runtime | MIT |
| [click 8.5.1](https://pypi.org/project/click/8.5.1/) | Runtime | BSD-3-Clause |
| [colorama 0.4.6](https://pypi.org/project/colorama/0.4.6/) | Verification | BSD License |
| [fastapi 0.168.1](https://pypi.org/project/fastapi/0.168.1/) | Runtime | MIT |
| [h11 0.16.0](https://pypi.org/project/h11/0.16.0/) | Runtime | MIT License |
| [httpcore2 2.18.1](https://pypi.org/project/httpcore2/2.18.1/) | Verification | BSD-3-Clause |
| [httpx2 2.18.1](https://pypi.org/project/httpx2/2.18.1/) | Verification | BSD-3-Clause |
| [httpx2-jsfetch 1.0](https://pypi.org/project/httpx2-jsfetch/1.0/) | Verification | BSD-3-Clause |
| [idna 3.22](https://pypi.org/project/idna/3.22/) | Runtime | BSD-3-Clause |
| [iniconfig 2.3.1](https://pypi.org/project/iniconfig/2.3.1/) | Verification | MIT |
| [opentelemetry-api 1.46.1](https://pypi.org/project/opentelemetry-api/1.46.1/) | Runtime | Apache-2.0 |
| [packaging 26.4](https://pypi.org/project/packaging/26.4/) | Verification | Apache-2.0 OR BSD-2-Clause |
| [pluggy 1.7.0](https://pypi.org/project/pluggy/1.7.0/) | Verification | MIT License |
| [psycopg2-binary 2.9.13](https://pypi.org/project/psycopg2-binary/2.9.13/) | Runtime | LGPL with exceptions |
| [pydantic 2.14.4](https://pypi.org/project/pydantic/2.14.4/) | Runtime | MIT |
| [pydantic-core 2.50.5](https://pypi.org/project/pydantic-core/2.50.5/) | Runtime | MIT |
| [pygments 2.21.0](https://pypi.org/project/pygments/2.21.0/) | Verification | BSD-2-Clause |
| [pytest 9.2.0](https://pypi.org/project/pytest/9.2.0/) | Verification | MIT |
| [ruff 0.17.7](https://pypi.org/project/ruff/0.17.7/) | Verification | MIT |
| [starlette 1.10.0](https://pypi.org/project/starlette/1.10.0/) | Runtime | BSD-3-Clause |
| [truststore 0.10.5](https://pypi.org/project/truststore/0.10.5/) | Verification | MIT |
| [typing-extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/) | Runtime | PSF-2.0 |
| [typing-inspection 0.4.5](https://pypi.org/project/typing-inspection/0.4.5/) | Runtime | MIT |
| [uvicorn 0.57.0](https://pypi.org/project/uvicorn/0.57.0/) | Runtime | BSD-3-Clause |

Python, PostgreSQL and the optional Debian-based container images retain their own terms. In particular, `psycopg2-binary` can include native client libraries: do not infer their notices from the wrapper alone. PostgreSQL 18 is an operator-installed dependency, and the optional local model service is selected by the operator. There is no JavaScript package runtime or CDN. The CI recipe uses pinned official checkout/setup actions and a checksum-checked Gitleaks archive; it does not redistribute those tools in the application.

## Operator-supplied dependencies

- [Odoo 19 Community](https://github.com/odoo/odoo/tree/19.0), [license](https://github.com/odoo/odoo/blob/19.0/LICENSE), [official image](https://hub.docker.com/_/odoo). The custom read-only add-on (`odoo_demo/addons/erp_analyst_reader`) explicitly declares `LGPL-3` in its manifest to align with Odoo 19 Community.
- [PostgreSQL](https://www.postgresql.org/about/licence/) 16 (ERP) or 18 (Quick/Portable) and Python 3.13 images are acquired by the operator. Debian and their included libraries have additional notices. Pinning a digest is not a guarantee of future patch availability.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) is an optional local executable, not linked to the backend or redistributed here. Model weights and their licenses, including Gemma, are separate. Do not distribute inferred rights, GGUF files, generated key material or local registries.
- [Playwright](https://github.com/microsoft/playwright-python) and a compatible browser are optional test tools. Screen recording and video conversion tooling are not linked to the application. Built-in styles use fonts provided by the system, with original SVG and CSS rather than downloaded template packs.
- [Orchestration probes](orchestration.md) run only in a separate research environment. They are not imported by the production application. No cloud API or subscription is a startup dependency.

**Note:** verify upstream image and package advisories before running outside an isolated local workstation.
