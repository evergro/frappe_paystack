---
title: Testing and continuous integration
---
## Development

### Python tests

Always name the app:

```bash
bench --site your-site run-tests --app frappe_paystack
```

> **Never run `bench run-tests` bare, or with `--app erpnext` or `--app payments`**, against a
> site whose data you care about. Their `before_tests` hooks delete data with raw SQL, leaving
> nothing to recover from. This app's own hook deletes nothing.

Frappe leaves ERPNext's `_Test*` fixture records behind, and disables the scheduler for the run.

### JavaScript tests

Vitest, over `js-tests/`:

```bash
cd apps/frappe_paystack
npm install
npm test            # or: npx vitest run
npm run test:watch
```

### Browser tests

Cypress specs live in `cypress/integration/` and drive the real POS, Webshop and portal screens.
They need a development server (`bench start`, developer mode on).

```bash
cd apps/frappe_paystack
npx cypress run     # or: npx cypress open
```

The base URL defaults to `http://localhost:8000`. Each spec creates its own fixtures and puts back
what it changed on teardown.

### Coverage

Run and report from `sites/`:

```bash
cd sites
../env/bin/python -m coverage run --rcfile=../apps/frappe_paystack/.coveragerc \
    -m frappe.utils.bench_helper frappe --site your-site run-tests --app frappe_paystack \
  && ../env/bin/python -m coverage report --rcfile=../apps/frappe_paystack/.coveragerc
```

Branch coverage is on and the report fails under 100%.

### Continuous integration locally

`docker/docker-compose.yml` runs the GitHub Actions jobs on your machine, against your working
tree, without touching any bench on the host.

```bash
cd apps/frappe_paystack
docker compose -f docker/docker-compose.yml run --rm quality      # lint and types
docker compose -f docker/docker-compose.yml run --rm security     # semgrep and pip-audit
docker compose -f docker/docker-compose.yml run --rm server-v15   # Python 3.12, frappe version-15
docker compose -f docker/docker-compose.yml run --rm server-v16   # Python 3.14, frappe version-16
```

See [../../docker/README.md](../../docker/README.md) for what each service covers and where it differs from
GitHub.

