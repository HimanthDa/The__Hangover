"""Back up the local SQLite database (Phase 10).

Copies db.sqlite3 to a timestamped file in <project>/backups/, so a
bad migration, a bad cleanup script or a disk problem does not lose
the local orders. Old backups are kept; delete them yourself when
you no longer need them.

On Vercel this command refuses to run: the live database lives in
/tmp and is wiped on every cold start, so a backup there would be
meaningless. The live fix is a real database (Postgres through
DATABASE_URL), not backups of an ephemeral file.
"""

import shutil
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Back up the local SQLite database to backups/ with a timestamp.'

    def handle(self, *args, **options):
        if getattr(settings, 'IS_VERCEL', False):
            raise CommandError(
                'Refusing to back up on Vercel: the live database is '
                'ephemeral (/tmp) and disappears on cold start. Use a '
                'real database (DATABASE_URL) for the live site instead.')
        db_path = Path(settings.DATABASES['default']['NAME'])
        if not db_path.exists():
            raise CommandError(f'Database file not found: {db_path}')
        backups_dir = Path(settings.BASE_DIR) / 'backups'
        backups_dir.mkdir(exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
        target = backups_dir / f'db-{stamp}.sqlite3'
        shutil.copy2(db_path, target)
        self.stdout.write(self.style.SUCCESS(f'Backup written: {target}'))
