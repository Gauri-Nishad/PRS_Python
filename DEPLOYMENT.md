# Property Palace deployment

## Render

1. Push this repository to GitHub.
2. In Render, choose **New > Blueprint** and select the repository.
3. Render uses `render.yaml` to create the web service and PostgreSQL database.
4. Enter the requested `ADMIN_EMAIL` and `ADMIN_PASSWORD` values.
5. Deploy, then open the generated Render URL.

The database tables are created when the application starts.

## User roles

- **Tenant:** registers, signs in, searches properties, opens detail pages, and contacts landlords.
- **Landlord:** registers and signs in, adds properties, views owned listings in **My account**, and deletes its own listings.
- **Admin:** signs in at `/dashboard` using `ADMIN_EMAIL` and `ADMIN_PASSWORD`, then views users, properties, and contact submissions.

## Environment variables

- `SECRET_KEY`: strong random value used to sign browser sessions.
- `DATABASE_URL`: PostgreSQL connection string on Render; SQLite is the local fallback.
- `ADMIN_EMAIL`: admin login email.
- `ADMIN_PASSWORD`: strong admin login password.

Never commit real secrets. Keep them in Render environment settings or a local `.env` file.
