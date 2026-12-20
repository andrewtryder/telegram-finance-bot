# Changelog

All notable changes to this project will be documented in this file.

This project uses [Release Please](https://github.com/googleapis/release-please) to automate version bumps, changelog updates, GitHub releases, and release tags from Conventional Commit messages.

## [0.7.3](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.7.2...telegram-finance-bot-v0.7.3) (2026-12-20)


### Bug Fixes

* resolve CodeQL clear-text logging and URL substring alerts ([#112](https://github.com/andrewtryder/telegram-finance-bot/issues/112)) ([6cc97ff](https://github.com/andrewtryder/telegram-finance-bot/commit/6cc97ffea59f490d6c5fc3c84c119f0d58909dbc))

## [0.7.2](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.7.1...telegram-finance-bot-v0.7.2) (2026-12-14)


### Continuous Integration

* restore codeql workflow for dependabot PRs ([#110](https://github.com/andrewtryder/telegram-finance-bot/issues/110)) ([2f794cb](https://github.com/andrewtryder/telegram-finance-bot/commit/2f794cb224e9c2cea12a40619cdc8eb70c977145))

## [0.7.1](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.7.0...telegram-finance-bot-v0.7.1) (2026-12-07)


### Code Refactoring

* **cleanup:** migrate legacy tests to finance_core and retire obsolete wrappers ([f9a3bfc](https://github.com/andrewtryder/telegram-finance-bot/commit/f9a3bfc62904f7f5a2194d5e6b938e888de20660))


### Documentation

* **hygiene:** align deployment docs, private config examples, and agent instructions ([3a2f602](https://github.com/andrewtryder/telegram-finance-bot/commit/3a2f60272400b74d68d6789fcfe7e6990645f0da))
* simplify getting started and document standalone Railway deployments ([dad20f5](https://github.com/andrewtryder/telegram-finance-bot/commit/dad20f5e9c99496c601cb30c8e138bf3d0ec4c90))


### Continuous Integration

* **pr-lint:** switch PR Lint from pull_request_target to pull_request ([f451b45](https://github.com/andrewtryder/telegram-finance-bot/commit/f451b45c20ea1e5b5083e64d75f39fc72541c64b))
* **workflows:** harden manual deploys, pin actions and CLIs, and clean release config ([37869bd](https://github.com/andrewtryder/telegram-finance-bot/commit/37869bdda66743356b4121451d782ed476217b32))

## [0.7.0](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.6.2...telegram-finance-bot-v0.7.0) (2026-12-07)


### Features

* **core:** introduce typed domain models, provider protocols, and classified exceptions ([5677a00](https://github.com/andrewtryder/telegram-finance-bot/commit/5677a00be8af62eadb6b2c4a081297f72b79c5e5))


### Bug Fixes

* **runtime:** wire DI cache/rate-limiter/metrics, harden shutdown readiness, and safeguard CI Railway sync ([a4a61a6](https://github.com/andrewtryder/telegram-finance-bot/commit/a4a61a6386043d89ac2981438995d44a15bf3832))
* **security:** enforce fail-closed access control, secret redaction, and input validation ([545758a](https://github.com/andrewtryder/telegram-finance-bot/commit/545758ae4062124d47d458860b31000bd1e421f2))
* **webhook:** harden deduplication, delivery semantics, and independent rate limiting ([8826081](https://github.com/andrewtryder/telegram-finance-bot/commit/8826081228df1e4d643b246d5384cb77de650526))


### Performance Improvements

* **async:** add bounded provider concurrency, selective retries, and single-flight cache ([ae42373](https://github.com/andrewtryder/telegram-finance-bot/commit/ae42373f74144f31e7f69eb79a75a166564a0202))


### Code Refactoring

* **cloudflare:** reduce cloudflare/webhook.py to thin transport adapter ([74585c4](https://github.com/andrewtryder/telegram-finance-bot/commit/74585c47a31b4d1d91d49b1e271f9197a8b714eb))
* **config:** replace import-time globals with validated Settings, DI bootstrap, and structured logging ([99021ab](https://github.com/andrewtryder/telegram-finance-bot/commit/99021abfe21cb90da978440c2b5554ee1b0eff5c))
* **core:** extract shared symbols, market sessions, calculations, and metrics ([7440bfd](https://github.com/andrewtryder/telegram-finance-bot/commit/7440bfd544d5a48772b8627809d6a353b257bd1b))
* **presentation:** unify HTML formatting and optimize dependency-free PNG chart renderer ([7fa6ed6](https://github.com/andrewtryder/telegram-finance-bot/commit/7fa6ed6f94da5388ace638bbcdbbdeb05a2ef055))
* **providers:** implement YFinanceProvider and YahooHTTPProvider with contract tests ([57fb525](https://github.com/andrewtryder/telegram-finance-bot/commit/57fb52534daf9678e25571cc48706cd68c511272))
* **services:** add shared application services, command registry, and dispatcher ([534c495](https://github.com/andrewtryder/telegram-finance-bot/commit/534c4952a6b6b63778d7fafd7a14f73d0698fed6))


### Documentation

* **railway:** prioritize Railway webhook deployment, config migration, and rollback guide ([3c920d5](https://github.com/andrewtryder/telegram-finance-bot/commit/3c920d5e0861eb1d22f4ec9013868ffd32059f72))


### Continuous Integration

* **hardening:** add coverage/mypy/Docker smoke tests and update documentation ([939b3e2](https://github.com/andrewtryder/telegram-finance-bot/commit/939b3e241561523fe50d536d89ddf23640e1a732))


### Tests

* add pytest-cov, reusable fixtures, and characterization test suite ([b1d3610](https://github.com/andrewtryder/telegram-finance-bot/commit/b1d36106ee3d8390e96172a747ffdf910d991684))

## [0.6.2](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.6.1...telegram-finance-bot-v0.6.2) (2026-12-06)


### Bug Fixes

* **cloudflare:** unpack fetch options as keyword args and prevent 503 retry storm ([79afce6](https://github.com/andrewtryder/telegram-finance-bot/commit/79afce654dd72adcb1830cfe1c1796728ac3350a))
* harden photo delivery fallback and fix market-session test assertions ([3118164](https://github.com/andrewtryder/telegram-finance-bot/commit/311816415f67e619735ca900f84deedea9479502))

## [0.6.1](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.6.0...telegram-finance-bot-v0.6.1) (2026-11-06)


### Bug Fixes

* **ci:** remove duplicate pr-lint and pull_request_target from ci-cd workflow ([f6a1042](https://github.com/andrewtryder/telegram-finance-bot/commit/f6a104259aa737498d1bb9078a2cf0c5060a962e))
* **ci:** use --frozen in ci-cd workflow, update uv.lock to 0.6.0, and configure release-please to bump uv.lock ([300e5ce](https://github.com/andrewtryder/telegram-finance-bot/commit/300e5ce53a0c18cb33499b7cef5376d6a339ce19))

## [0.6.0](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.5.4...telegram-finance-bot-v0.6.0) (2026-11-06)


### Features

* simplify to stateless stock bot with extended-hours pricing ([943b9bc](https://github.com/andrewtryder/telegram-finance-bot/commit/943b9bc4d833771877c545032e97c0c34fe9bb97))


### Bug Fixes

* **ci:** pin setup-uv action version and configure codeql for python ([06a39ee](https://github.com/andrewtryder/telegram-finance-bot/commit/06a39eec8ed7021333cc5fcf9b67f3e18ad6fc55))
* **ci:** use GITHUB_TOKEN in release-please to avoid expired secret error ([548d164](https://github.com/andrewtryder/telegram-finance-bot/commit/548d164869ed67232dcc88566337876595269c98))
* **cloudflare:** add disable_python_external_sdk compatibility flag for deployment ([99ae8b1](https://github.com/andrewtryder/telegram-finance-bot/commit/99ae8b161003785826584f70ea2f308c26888d97))
* enforce strict extended-hours freshness, concurrent webhooks, and worker stability ([85e3a4b](https://github.com/andrewtryder/telegram-finance-bot/commit/85e3a4bca63aa03adb15bfa33079d657252978d9))
* sanitize tokens in timeout exceptions, remove pseudo-week range, and serialize concurrent duplicate webhooks ([9388dd4](https://github.com/andrewtryder/telegram-finance-bot/commit/9388dd4b7ae7af5a122966b74d586d3132f64fd9))


### Code Refactoring

* migrate to uv and implement python cloudflare worker ([7e8085d](https://github.com/andrewtryder/telegram-finance-bot/commit/7e8085d7ae08b302e5fca369f5a7083967596736))
* migrate to uv and implement python cloudflare worker ([72446b8](https://github.com/andrewtryder/telegram-finance-bot/commit/72446b8203306c109363f220ac0f7f72a721a70c))


### Documentation

* add deployment modes and hosting migration guide ([ad992ae](https://github.com/andrewtryder/telegram-finance-bot/commit/ad992ae58b0b67f70a6300880a5fec097b16e82b))
* add deployment modes and hosting migration guide ([79f591a](https://github.com/andrewtryder/telegram-finance-bot/commit/79f591af7cdc4bec32a859148fdfca47eaa7c20b))
* add explicit license section and update CodeQL notes ([e735ddf](https://github.com/andrewtryder/telegram-finance-bot/commit/e735ddf23f47c032f16df36a2916c237b4cc2623))
* address review comments on deployment guide ([dca7eb5](https://github.com/andrewtryder/telegram-finance-bot/commit/dca7eb581e0f25071a93a6646bfe6b07d6d68edd))
* finalize deployment matrix, safe webhook switching, and D1 guide ([4e81fa6](https://github.com/andrewtryder/telegram-finance-bot/commit/4e81fa6a4f08c0640a91028113043666393169ad))


### Tests

* assert website label in stockinfo test without triggering CodeQL substring rule ([8b334e3](https://github.com/andrewtryder/telegram-finance-bot/commit/8b334e3ace4abf8d7206a53d5f3668e40801b7b3))
* refine URL assertion in worker test to satisfy CodeQL scanner ([625765d](https://github.com/andrewtryder/telegram-finance-bot/commit/625765d2e4e92eca9752ffbe9acd281bb2c87c8d))

## [0.5.4](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.5.3...telegram-finance-bot-v0.5.4) (2026-10-22)


### Bug Fixes

* handle edited command messages ([d95ee48](https://github.com/andrewtryder/telegram-finance-bot/commit/d95ee48b2d94b6a7f88bdbca3d6560cf75f7bbb7))
* handle edited command messages ([fce3e11](https://github.com/andrewtryder/telegram-finance-bot/commit/fce3e1175c2f6f85ef08ba208d312fe0ca754a0f))

## [0.5.3](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.5.2...telegram-finance-bot-v0.5.3) (2026-10-20)


### Bug Fixes

* ignore network timeouts in honeybadger and consolidate dependabot updates ([#73](https://github.com/andrewtryder/telegram-finance-bot/issues/73)) ([0d48366](https://github.com/andrewtryder/telegram-finance-bot/commit/0d483664a52ed3131ece68f1ad9a3fb503422e8c))

## [0.5.2](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.5.1...telegram-finance-bot-v0.5.2) (2026-09-20)


### Bug Fixes

* **deps:** bump anyio 4.14.1-&gt;4.14.2 to patch critical CVEs ([#64](https://github.com/andrewtryder/telegram-finance-bot/issues/64)) ([6d8baec](https://github.com/andrewtryder/telegram-finance-bot/commit/6d8baecd446a596947f3abeaa4d62165db312d3b)), closes [#63](https://github.com/andrewtryder/telegram-finance-bot/issues/63)

## [0.5.1](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.5.0...telegram-finance-bot-v0.5.1) (2026-08-31)


### Bug Fixes

* **ci:** add explicit permissions block to ci-cd workflow ([#53](https://github.com/andrewtryder/telegram-finance-bot/issues/53)) ([a430487](https://github.com/andrewtryder/telegram-finance-bot/commit/a4304875afb706224636079ae8cf68784cc24cfd))

## [0.5.0](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-finance-bot-v0.4.0...telegram-finance-bot-v0.5.0) (2026-07-19)


### Features

* add Honeybadger error reporting and compact message layouts ([bdf12b2](https://github.com/andrewtryder/telegram-finance-bot/commit/bdf12b2b48ce1652a5c7adcd6afb3ee3d0ee8676))
* add support for ALLOWED_CHAT_IDS=0 and robust quote parsing ([5a8a114](https://github.com/andrewtryder/telegram-finance-bot/commit/5a8a114f75dd24e2b31f4e51264b4544d5a957df))
* add support for ALLOWED_CHAT_IDS=0 and robust quote parsing ([b641151](https://github.com/andrewtryder/telegram-finance-bot/commit/b641151b84074f52750b4a9fd3ed80653df4a635))
* add watchlists, charts, alerts, and hardening fixes ([1d15422](https://github.com/andrewtryder/telegram-finance-bot/commit/1d15422e222bb55b883cd06ac3d44d18dad7ed82))
* crypto across commands, admin stats, and chart polish ([29d4798](https://github.com/andrewtryder/telegram-finance-bot/commit/29d479875081a07aa9c3a7c4fd3d37ef320fefe8))
* crypto support, admin stats, and bot polish ([065d233](https://github.com/andrewtryder/telegram-finance-bot/commit/065d2331a50a8fdcc673fe925d5b8e4f035b9cda))
* implement rich quote cards and contextual help ([3373a04](https://github.com/andrewtryder/telegram-finance-bot/commit/3373a04e0f33fe5a75e88e0d7867b17866aaa129))
* implement rich quote cards and contextual help ([f5fba94](https://github.com/andrewtryder/telegram-finance-bot/commit/f5fba94be04642d876704016cade255ee3ac5831))
* migrate /search to yfinance and drop Twelve Data ([09ffb64](https://github.com/andrewtryder/telegram-finance-bot/commit/09ffb6412483a4d37834047c94990f3fad9db0bd))
* remove menu bar and reply keyboard from chats and channels ([bf67248](https://github.com/andrewtryder/telegram-finance-bot/commit/bf67248b2f07edb6a21370d7553d3354e8356cb2))
* rename project to telegram-finance-bot ([15aa51b](https://github.com/andrewtryder/telegram-finance-bot/commit/15aa51b3e3010b2bdd665c447d0080c94902064b))


### Documentation

* document chat-owned alerts and slim the README ([65c9e3f](https://github.com/andrewtryder/telegram-finance-bot/commit/65c9e3f4ade8c47daf168d8b18e0ef7c5d9ab010))

## [0.4.0](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-stock-price-bot-v0.3.0...telegram-stock-price-bot-v0.4.0) (2026-07-19)


### Features

* add Honeybadger error reporting and compact message layouts ([bdf12b2](https://github.com/andrewtryder/telegram-finance-bot/commit/bdf12b2b48ce1652a5c7adcd6afb3ee3d0ee8676))
* add watchlists, charts, alerts, and hardening fixes ([1d15422](https://github.com/andrewtryder/telegram-finance-bot/commit/1d15422e222bb55b883cd06ac3d44d18dad7ed82))
* crypto across commands, admin stats, and chart polish ([29d4798](https://github.com/andrewtryder/telegram-finance-bot/commit/29d479875081a07aa9c3a7c4fd3d37ef320fefe8))
* crypto support, admin stats, and bot polish ([065d233](https://github.com/andrewtryder/telegram-finance-bot/commit/065d2331a50a8fdcc673fe925d5b8e4f035b9cda))
* migrate /search to yfinance and drop Twelve Data ([09ffb64](https://github.com/andrewtryder/telegram-finance-bot/commit/09ffb6412483a4d37834047c94990f3fad9db0bd))
* remove menu bar and reply keyboard from chats and channels ([bf67248](https://github.com/andrewtryder/telegram-finance-bot/commit/bf67248b2f07edb6a21370d7553d3354e8356cb2))


### Documentation

* document chat-owned alerts and slim the README ([65c9e3f](https://github.com/andrewtryder/telegram-finance-bot/commit/65c9e3f4ade8c47daf168d8b18e0ef7c5d9ab010))

## [0.3.0](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-stock-price-bot-v0.2.0...telegram-stock-price-bot-v0.3.0) (2026-07-08)


### Features

* implement rich quote cards and contextual help ([3373a04](https://github.com/andrewtryder/telegram-finance-bot/commit/3373a04e0f33fe5a75e88e0d7867b17866aaa129))
* implement rich quote cards and contextual help ([f5fba94](https://github.com/andrewtryder/telegram-finance-bot/commit/f5fba94be04642d876704016cade255ee3ac5831))

## [0.2.0](https://github.com/andrewtryder/telegram-finance-bot/compare/telegram-stock-price-bot-v0.1.0...telegram-stock-price-bot-v0.2.0) (2026-07-07)


### Features

* add support for ALLOWED_CHAT_IDS=0 and robust quote parsing ([5a8a114](https://github.com/andrewtryder/telegram-finance-bot/commit/5a8a114f75dd24e2b31f4e51264b4544d5a957df))
* add support for ALLOWED_CHAT_IDS=0 and robust quote parsing ([b641151](https://github.com/andrewtryder/telegram-finance-bot/commit/b641151b84074f52750b4a9fd3ed80653df4a635))

## 0.1.0

- Baseline version for automated Release Please management.
