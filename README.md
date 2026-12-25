# Integration health engine
    pip install -r requirements.txt
    python make_sample_data.py      # sample data only
    uvicorn app.main:app --reload   # http://127.0.0.1:8000/docs
    python -m unittest
Real logs: replace the files in data/ (or set DATA_DIR) and check ALIASES in app/loader.py.
