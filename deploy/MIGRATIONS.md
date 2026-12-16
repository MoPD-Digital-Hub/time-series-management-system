# Migrations

Migration files are ignored by git (`**/migrations/` in `.gitignore`). Each deploy runs
`makemigrations` on the production server, so the files there are the only record of how the
production database was built. Two things follow from that:

- A developer's database and production's can drift apart, and nobody sees it in review.
- If the server's files are lost, Django no longer knows which changes the database already has.

The deploy now guards against the worst cases: it archives the server's migration files before every
run (`~/tsms-migration-backups/`, last 30 kept), runs `makemigrations --noinput` so it fails instead
of hanging on a question, and does not restart the service if a step fails.

## Moving migrations into git

This is the real fix. It has to start on the production server, because that is where the true
history is. Do not commit migrations generated on a laptop: they would not match what production has
applied, and `git pull` on the server would refuse to overwrite its untracked copies.

1. On the server, check nothing is pending, then copy the files out:

   ```bash
   cd /mnt/data/time-series-management-system/core
   poetry run python manage.py makemigrations --check --dry-run
   tar czf ~/tsms-migrations.tgz $(find . -path '*/migrations/*.py')
   ```

2. On a laptop, on a new branch: unpack that archive over `core/`, remove the three `migrations`
   lines from `.gitignore`, and commit the files.

3. Point a local database at them to prove they build from nothing:

   ```bash
   python manage.py migrate          # on an empty database
   python manage.py makemigrations --check --dry-run
   ```

4. In `.github/workflows/production.yml`, drop the `makemigrations` step so the deploy only runs
   `migrate`, and add `makemigrations --check --dry-run` to a pull-request check so a model change
   without its migration cannot be merged.

5. Deploy once by hand. On the server the files are now tracked, so before `git pull` move the old
   untracked copies aside (the archive from step 1 is the backup); the pulled files are identical.

After this, model changes are made with `makemigrations` on a laptop and reviewed like any other code.
