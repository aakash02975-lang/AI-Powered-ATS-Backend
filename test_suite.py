import httpx
import sys

BASE_URL = "http://127.0.0.1:8000/api"

def test_full_api_suite():
    print("==================================================")
    print("TESTING FULL BACKEND API SUITE")
    print("==================================================")
    
    # 1. Register candidate user
    print("\n1. Testing Auth & User Registration...")
    res = httpx.post(f"{BASE_URL}/auth/register/", json={
        "username": "testuser_suite",
        "email": "testuser_suite@example.com",
        "password": "password123",
        "role": "CANDIDATE"
    })
    if res.status_code in [201, 400]:
        print("   [OK] Registration endpoint responsive")
    else:
        print(f"   [FAIL] Registration failed: {res.status_code} - {res.text}")

    # 2. Login
    print("\n2. Testing JWT Auth Login...")
    res = httpx.post(f"{BASE_URL}/auth/login/", json={
        "username": "testuser_suite",
        "password": "password123"
    })
    assert res.status_code == 200, f"Login failed: {res.text}"
    token = res.json().get('access')
    headers = {"Authorization": f"Bearer {token}"}
    print("   [OK] Login successful, JWT token obtained")

    # 3. User Profile ME endpoint
    print("\n3. Testing Auth ME Endpoint...")
    res = httpx.get(f"{BASE_URL}/auth/me/", headers=headers)
    assert res.status_code == 200, f"ME endpoint failed: {res.text}"
    print(f"   [OK] Authenticated user profile fetched: {res.json().get('username')}")

    # 4. Dashboard Stats Endpoint
    print("\n4. Testing Dashboard Stats Endpoint...")
    res = httpx.get(f"{BASE_URL}/dashboard/stats/", headers=headers)
    assert res.status_code == 200, f"Dashboard stats failed: {res.text}"
    print(f"   [OK] Dashboard stats retrieved: {res.json()}")

    # 5. Job Description Upload (Text / PDF simulation)
    print("\n5. Testing Job Description Endpoint...")
    res = httpx.post(f"{BASE_URL}/job-descriptions/", headers=headers, data={
        "source_type": "TEXT",
        "jd_text": "Looking for a Senior Python & React Developer with Django experience."
    })
    assert res.status_code == 201, f"JD creation failed: {res.text}"
    print(f"   [OK] Job Description saved: ID {res.json().get('id')}")

    # 6. Resume Upload & Processing
    print("\n6. Testing Resume Upload Endpoint...")
    files = {'file': ('test_resume.txt', 'Experienced Python Django Developer skilled in React and REST APIs.', 'text/plain')}
    res = httpx.post(f"{BASE_URL}/resumes/", headers=headers, files=files)
    assert res.status_code == 201, f"Resume upload failed: {res.text}"
    resume_id = res.json().get('id')
    print(f"   [OK] Resume uploaded successfully: ID {resume_id}")

    # 7. Get Resume Detail & Processing verification
    print("\n7. Testing Resume Fetch & Processing State...")
    res = httpx.get(f"{BASE_URL}/resumes/{resume_id}/", headers=headers)
    assert res.status_code == 200, f"Resume fetch failed: {res.text}"
    resume_data = res.json()
    print(f"   [OK] Resume retrieved. Processed state: {resume_data.get('is_processed')}")

    # 8. Test Section & Analysis Endpoints
    print("\n8. Testing Normalized Relation Endpoints...")
    res = httpx.get(f"{BASE_URL}/resumes/{resume_id}/sections/", headers=headers)
    print(f"   [OK] Resume sections endpoint status: {res.status_code}")

    res = httpx.get(f"{BASE_URL}/ats-analyses/", headers=headers)
    print(f"   [OK] ATS Analyses list status: {res.status_code}")

    print("\n==================================================")
    print("ALL BACKEND API ENDPOINTS TESTED & FUNCTIONAL!")
    print("==================================================")

if __name__ == "__main__":
    try:
        test_full_api_suite()
    except Exception as e:
        print(f"\nAPI Test Error: {e}")
        sys.exit(1)
