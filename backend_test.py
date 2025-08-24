import requests
import sys
import json
from datetime import datetime
import time

class PeerWiseAPITester:
    def __init__(self, base_url="https://problem-solved-2.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.token = None
        self.user_id = None
        self.tests_run = 0
        self.tests_passed = 0
        self.created_thread_id = None
        self.created_response_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None):
        """Run a single API test"""
        url = f"{self.api_url}/{endpoint}"
        test_headers = {'Content-Type': 'application/json'}
        
        if self.token:
            test_headers['Authorization'] = f'Bearer {self.token}'
        
        if headers:
            test_headers.update(headers)

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=test_headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=test_headers, timeout=10)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=test_headers, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=test_headers, timeout=10)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    print(f"   Response: {json.dumps(response_data, indent=2)[:200]}...")
                    return True, response_data
                except:
                    return True, {}
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                try:
                    error_data = response.json()
                    print(f"   Error: {error_data}")
                except:
                    print(f"   Error: {response.text}")
                return False, {}

        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_register(self):
        """Test user registration"""
        timestamp = int(time.time())
        test_user_data = {
            "username": f"testuser_{timestamp}",
            "email": f"test_{timestamp}@example.com",
            "password": "TestPass123!"
        }
        
        success, response = self.run_test(
            "User Registration",
            "POST",
            "auth/register",
            201,
            data=test_user_data
        )
        
        if success and 'access_token' in response:
            self.token = response['access_token']
            self.user_id = response['user']['id']
            print(f"   Registered user: {response['user']['username']}")
            return True
        return False

    def test_login(self):
        """Test user login with existing credentials"""
        # First register a user
        timestamp = int(time.time())
        register_data = {
            "username": f"logintest_{timestamp}",
            "email": f"logintest_{timestamp}@example.com",
            "password": "LoginTest123!"
        }
        
        # Register user
        success, _ = self.run_test(
            "Register for Login Test",
            "POST",
            "auth/register",
            201,
            data=register_data
        )
        
        if not success:
            return False
        
        # Now test login
        login_data = {
            "email": register_data["email"],
            "password": register_data["password"]
        }
        
        success, response = self.run_test(
            "User Login",
            "POST",
            "auth/login",
            200,
            data=login_data
        )
        
        if success and 'access_token' in response:
            self.token = response['access_token']
            self.user_id = response['user']['id']
            print(f"   Logged in user: {response['user']['username']}")
            return True
        return False

    def test_get_profile(self):
        """Test getting user profile"""
        success, response = self.run_test(
            "Get User Profile",
            "GET",
            "profile",
            200
        )
        
        if success and 'username' in response:
            print(f"   Profile: {response['username']}, Credits: {response.get('credits', 0)}")
            return True
        return False

    def test_create_thread(self):
        """Test creating a new thread"""
        thread_data = {
            "title": "Test Problem: How to learn Python?",
            "description": "I'm a beginner and want to learn Python programming. What are the best resources and approaches?"
        }
        
        success, response = self.run_test(
            "Create Thread",
            "POST",
            "threads",
            201,
            data=thread_data
        )
        
        if success and 'id' in response:
            self.created_thread_id = response['id']
            print(f"   Created thread: {response['title']}")
            return True
        return False

    def test_get_threads(self):
        """Test getting all threads"""
        success, response = self.run_test(
            "Get All Threads",
            "GET",
            "threads",
            200
        )
        
        if success and isinstance(response, list):
            print(f"   Found {len(response)} threads")
            return True
        return False

    def test_get_thread_by_id(self):
        """Test getting a specific thread by ID"""
        if not self.created_thread_id:
            print("❌ No thread ID available for testing")
            return False
        
        success, response = self.run_test(
            "Get Thread by ID",
            "GET",
            f"threads/{self.created_thread_id}",
            200
        )
        
        if success and 'id' in response:
            print(f"   Retrieved thread: {response['title']}")
            return True
        return False

    def test_create_response(self):
        """Test creating a response to a thread"""
        if not self.created_thread_id:
            print("❌ No thread ID available for testing")
            return False
        
        response_data = {
            "content": "Great question! I recommend starting with Python.org's official tutorial and then trying some hands-on projects. Here's a helpful video: https://www.youtube.com/watch?v=rfscVS0vtbw"
        }
        
        success, response = self.run_test(
            "Create Response",
            "POST",
            f"threads/{self.created_thread_id}/responses",
            201,
            data=response_data
        )
        
        if success and 'id' in response:
            self.created_response_id = response['id']
            print(f"   Created response with YouTube detection: {response.get('is_youtube_link', False)}")
            return True
        return False

    def test_get_responses(self):
        """Test getting responses for a thread"""
        if not self.created_thread_id:
            print("❌ No thread ID available for testing")
            return False
        
        success, response = self.run_test(
            "Get Thread Responses",
            "GET",
            f"threads/{self.created_thread_id}/responses",
            200
        )
        
        if success and isinstance(response, list):
            print(f"   Found {len(response)} responses")
            return True
        return False

    def test_vote_response(self):
        """Test voting on a response"""
        if not self.created_response_id:
            print("❌ No response ID available for testing")
            return False
        
        vote_data = {"vote_type": "up"}
        
        success, response = self.run_test(
            "Vote on Response (Thumbs Up)",
            "POST",
            f"responses/{self.created_response_id}/vote",
            200,
            data=vote_data
        )
        
        if success:
            print("   Vote recorded successfully")
            return True
        return False

    def test_vote_change(self):
        """Test changing vote from up to down"""
        if not self.created_response_id:
            print("❌ No response ID available for testing")
            return False
        
        vote_data = {"vote_type": "down"}
        
        success, response = self.run_test(
            "Change Vote (Thumbs Down)",
            "POST",
            f"responses/{self.created_response_id}/vote",
            200,
            data=vote_data
        )
        
        if success:
            print("   Vote change recorded successfully")
            return True
        return False

    def test_get_rewards(self):
        """Test getting available rewards"""
        success, response = self.run_test(
            "Get Rewards",
            "GET",
            "rewards",
            200
        )
        
        if success and isinstance(response, list):
            print(f"   Found {len(response)} rewards")
            for reward in response[:3]:  # Show first 3 rewards
                print(f"     - {reward['name']}: {reward['cost']} credits")
            return True
        return False

    def test_redeem_reward_insufficient_credits(self):
        """Test redeeming reward with insufficient credits"""
        # Try to redeem expensive reward (should fail)
        success, response = self.run_test(
            "Redeem Reward (Insufficient Credits)",
            "POST",
            "rewards/6/redeem",  # PeerWise T-Shirt costs 500 credits
            400  # Expecting 400 Bad Request
        )
        
        if success:
            print("   Correctly rejected due to insufficient credits")
            return True
        return False

def main():
    print("🚀 Starting PeerWise API Testing...")
    print("=" * 60)
    
    tester = PeerWiseAPITester()
    
    # Test sequence
    test_results = []
    
    # Authentication Tests
    print("\n📝 AUTHENTICATION TESTS")
    print("-" * 30)
    test_results.append(("Register User", tester.test_register()))
    test_results.append(("Login User", tester.test_login()))
    test_results.append(("Get Profile", tester.test_get_profile()))
    
    # Thread Tests
    print("\n🧵 THREAD TESTS")
    print("-" * 30)
    test_results.append(("Create Thread", tester.test_create_thread()))
    test_results.append(("Get All Threads", tester.test_get_threads()))
    test_results.append(("Get Thread by ID", tester.test_get_thread_by_id()))
    
    # Response Tests
    print("\n💬 RESPONSE TESTS")
    print("-" * 30)
    test_results.append(("Create Response", tester.test_create_response()))
    test_results.append(("Get Responses", tester.test_get_responses()))
    
    # Voting Tests
    print("\n👍 VOTING TESTS")
    print("-" * 30)
    test_results.append(("Vote Response Up", tester.test_vote_response()))
    test_results.append(("Change Vote to Down", tester.test_vote_change()))
    
    # Rewards Tests
    print("\n🏆 REWARDS TESTS")
    print("-" * 30)
    test_results.append(("Get Rewards", tester.test_get_rewards()))
    test_results.append(("Redeem Reward (Insufficient)", tester.test_redeem_reward_insufficient_credits()))
    
    # Final Results
    print("\n" + "=" * 60)
    print("📊 TEST RESULTS SUMMARY")
    print("=" * 60)
    
    for test_name, result in test_results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"{status} {test_name}")
    
    print(f"\n📈 Overall: {tester.tests_passed}/{tester.tests_run} tests passed")
    
    if tester.tests_passed == tester.tests_run:
        print("🎉 All tests passed! Backend API is working correctly.")
        return 0
    else:
        print("⚠️  Some tests failed. Please check the backend implementation.")
        return 1

if __name__ == "__main__":
    sys.exit(main())