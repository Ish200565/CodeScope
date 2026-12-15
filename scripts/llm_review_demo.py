from app.analysis.models import ReviewContext
from app.db import SessionLocal
from app.models import Run
from app.review.analyzer import get_chain, llm_review

with SessionLocal() as db:
    run = db.query(Run).filter(Run.context.isnot(None)).order_by(Run.created_at.desc()).first()

review = ReviewContext.model_validate(run.context)
findings, errors = llm_review(review, get_chain())

for f in findings:
    print(f"\n[{f.severity.upper()}] {f.path}:{f.line} ({f.function}) {f.title}")
    print("  ", f.explanation)
    if f.suggestion:
        print("   fix:", f.suggestion)
print("\nerrors:", errors)