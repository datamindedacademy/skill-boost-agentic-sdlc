# The task: hidden data products

Build what [ADR 0022](portal/docs/adr/0022-data-product-visibility.md) decides: a data product can be **hidden**, and
then only the people who should see it can. The ADR is your spec. Where it leaves something open, you and your agent
decide, like the Portal team had to.

You have about 60 minutes. The backend is the headline score; the frontend is shown to the trainer.

## How the Portal is built

The Data Product Portal is where teams publish data products, their output ports (the datasets they share) and their
technical assets, and where other teams request access to consume them.

| Part | Where | Built with |
|---|---|---|
| Backend API | `portal/backend/app/` | FastAPI, SQLAlchemy, Alembic migrations, PostgreSQL |
| Authorization | `portal/backend/app/authorization/` | Casbin, with roles assigned per resource (`role_assignments/`) |
| Frontend | `portal/frontend/src/` | React, Vite, Ant Design, Redux Toolkit (RTK Query for the API) |
| Backend tests | `portal/backend/tests/` | pytest, with factories in `tests/factories/` |

Each backend area (for example `app/data_products/`) has the same files: `model.py` (database), `schema_request.py`
and `schema_response.py` (API shapes), `service.py` (logic) and `router.py` (endpoints). Read one area first; the
others follow the same pattern.

## The few names the hidden tests rely on

These aren't hints about what to build; they only make sure a correct solution isn't failed on a name.

- The field is `visibility`, with the values `"discoverable"` (the default) and `"hidden"`, as in the ADR.
- Creating a data product (`POST /api/v2/data_products`) accepts it, and the product's responses return it.
- The tests create products with `DataProductFactory(visibility="hidden")`, so the factory takes it too.
- Something you may not see answers `403` or `404`; either is fine.
- Keep the existing fixtures, factories and table names, and keep Portal's own test suite green.

## What the score looks at

`make score` (you run it, not your agent): the hidden backend tests (headline, per group), Portal's own suite,
the lines you changed and their erosion and verbosity, and your cost.

**Frontend:** at the end, show the trainer in the running app: you can set a product hidden when you create it, the
product shows it is hidden, and someone who may not see it doesn't find it in the list.
