import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ats_backend.settings')
django.setup()

from core.models import Resume
from core.tasks import process_resume

def fix_all_resumes():
    resumes = Resume.objects.all()
    print(f"Found {resumes.count()} total resumes in database.")
    for r in resumes:
        print(f"Processing resume ID {r.id}: {r.original_filename}...")
        try:
            process_resume(r.id)
            r.refresh_from_db()
            print(f"  [OK] Resume ID {r.id} processed successfully! ATS Score: {r.ats_score}")
        except Exception as e:
            print(f"  [ERROR] Processing resume {r.id}: {e}")

if __name__ == '__main__':
    fix_all_resumes()
