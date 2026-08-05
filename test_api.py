import httpx

BASE_URL = "http://127.0.0.1:8000/api"

def test_api():
    print("Testing backend APIs deeper...")
    
    # 1. Register Recruiter
    print("1. Registering Recruiter...")
    res = httpx.post(f"{BASE_URL}/auth/register/", json={
        "username": "recruiter1",
        "email": "rec1@example.com",
        "password": "password123",
        "role": "RECRUITER"
    })
    
    # 2. Login Recruiter
    res = httpx.post(f"{BASE_URL}/auth/login/", json={
        "username": "recruiter1",
        "password": "password123"
    })
    rec_token = res.json().get('access')
    rec_headers = {"Authorization": f"Bearer {rec_token}"}
    
    # 3. Create Job
    print("3. Creating Job...")
    res = httpx.post(f"{BASE_URL}/jobs/", headers=rec_headers, json={
        "title": "Software Engineer",
        "description": "Develop cool things",
        "required_skills": ["Python", "Django"]
    })
    print(f"Create Job: {res.status_code} - {res.text}")
    
    if res.status_code == 201:
        job_id = res.json().get("id")
    else:
        job_id = None
        
    # 4. Upload Resume as Candidate
    print("4. Uploading Resume...")
    # Register candidate
    httpx.post(f"{BASE_URL}/auth/register/", json={
        "username": "cand2",
        "email": "cand2@example.com",
        "password": "password123",
        "role": "CANDIDATE"
    })
    res = httpx.post(f"{BASE_URL}/auth/login/", json={
        "username": "cand2",
        "password": "password123"
    })
    cand_token = res.json().get('access')
    cand_headers = {"Authorization": f"Bearer {cand_token}"}
    
    # Upload file
    files = {'file': ('resume.txt', 'This is a sample resume with Python and Django skills.', 'text/plain')}
    data = {}
    if job_id:
        data['target_job'] = job_id
        
    res = httpx.post(f"{BASE_URL}/resumes/", headers=cand_headers, data=data, files=files)
    print(f"Upload Resume: {res.status_code} - {res.text}")
    
    if res.status_code == 201:
        resume_id = res.json().get('id')
        res = httpx.get(f"{BASE_URL}/resumes/{resume_id}/", headers=cand_headers)
        print(f"Get Resume: {res.status_code} - {res.text}")

if __name__ == "__main__":
    test_api()
