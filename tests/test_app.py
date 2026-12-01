import asyncio
import os
import sys
from unittest.mock import patch

# Ensure project root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import init_db, get_db, adapt_sql
import httpx
from main import app


async def run_tests():
    print("--- STARTING TESTS ---")
    init_db()

    created_emails = []
    sent_otps = {}

    async def fake_send_otp_email(to_email: str, otp_code: str) -> bool:
        sent_otps[to_email.lower()] = otp_code
        return True

    # Use AsyncClient with ASGI transport
    transport = httpx.ASGITransport(app=app)
    try:
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Register User 1
            u1_email = f"user1_{os.urandom(3).hex()}@example.com"
            created_emails.append(u1_email)
            r1 = await client.post("/api/auth/register", json={"email": u1_email, "password": "password123"})
            assert r1.status_code == 200, f"Register U1 failed: {r1.text}"
            print("✓ User 1 registration successful")

            u1_cookie = r1.cookies.get("access_token")
            assert u1_cookie is not None, "Cookie not set on registration"
            headers_u1 = {"Cookie": f"access_token={u1_cookie}"}

            # 2. Test Word Lookup DOES NOT auto-save
            r_lookup = await client.post(
                "/api/lookup",
                json={"query": "resilient", "source_lang": "English", "target_lang": "Spanish"},
                headers=headers_u1,
            )
            assert r_lookup.status_code == 200, f"Lookup failed: {r_lookup.text}"
            data = r_lookup.json()
            assert data["success"] is True
            assert data["is_saved"] is False, "Lookup should NOT auto-save anymore!"
            print("✓ Lookup successful and confirmed NOT auto-saved (is_saved = False)")

            # Verify vocabulary is still 0
            r_vocab_empty = await client.get("/api/vocab", headers=headers_u1)
            assert len(r_vocab_empty.json()["items"]) == 0, "Vocab should be empty after pure search!"
            print("✓ Verified vocabulary count is 0 after search")

            # 3. Explicitly Save Word via /api/vocab/save
            word_data = data["data"]
            r_save = await client.post("/api/vocab/save", json=word_data, headers=headers_u1)
            assert r_save.status_code == 200
            save_res = r_save.json()
            assert save_res["success"] is True
            saved_word_id = save_res["data"]["id"]
            print(f"✓ Explicit save successful: ID {saved_word_id}")

            # 4. Verify word now appears in User 1's vocabulary
            r_vocab1 = await client.get("/api/vocab", headers=headers_u1)
            assert r_vocab1.status_code == 200
            items1 = r_vocab1.json()["items"]
            assert len(items1) == 1
            assert items1[0]["clean_word"] == "resilient"
            print("✓ Word verified in User 1 vocabulary bank")

            # 5. Verify searching the same word now reports is_saved = True
            r_lookup_again = await client.post(
                "/api/lookup",
                json={"query": "resilient", "source_lang": "English", "target_lang": "Spanish"},
                headers=headers_u1,
            )
            assert r_lookup_again.json()["is_saved"] is True
            print("✓ Re-searching saved word correctly reports is_saved = True")

            # 6. Toggle Important & Add Notes
            r_star = await client.patch(f"/api/vocab/{saved_word_id}/important", headers=headers_u1)
            assert r_star.status_code == 200
            assert r_star.json()["is_important"] is True

            r_notes = await client.patch(
                f"/api/vocab/{saved_word_id}/notes",
                json={"notes": "Key word for leadership interview."},
                headers=headers_u1,
            )
            assert r_notes.status_code == 200
            r_item = await client.get(f"/api/vocab/{saved_word_id}", headers=headers_u1)
            assert r_item.json()["notes"] == "Key word for leadership interview."
            print("✓ Star toggle & personal notes working")

            # 7. REGISTER USER 2 & TEST PRIVACY ISOLATION
            u2_email = f"user2_{os.urandom(3).hex()}@example.com"
            created_emails.append(u2_email)
            r2 = await client.post("/api/auth/register", json={"email": u2_email, "password": "password123"})
            assert r2.status_code == 200
            u2_cookie = r2.cookies.get("access_token")
            headers_u2 = {"Cookie": f"access_token={u2_cookie}"}

            r_vocab2 = await client.get("/api/vocab", headers=headers_u2)
            assert len(r_vocab2.json()["items"]) == 0, "Privacy breach! User 2 saw User 1's items"
            r_unauth_access = await client.get(f"/api/vocab/{saved_word_id}", headers=headers_u2)
            assert r_unauth_access.status_code == 404, "User 2 was able to view User 1's word!"
            print("✓ Privacy isolation verified")

            # 8. Delete Word for User 1
            r_del = await client.delete(f"/api/vocab/{saved_word_id}", headers=headers_u1)
            assert r_del.status_code == 200
            print("✓ Word deletion working")

            # 9. FORGOT PASSWORD / 6-DIGIT EMAIL OTP LOGIN + OPTIONAL PASSWORD CHANGE
            with patch("routers.auth_routes.send_otp_email", side_effect=fake_send_otp_email):
                # Non-existent email still returns generic 200
                r_unknown = await client.post("/api/auth/forgot-password", json={"email": "nobody_here@example.com"})
                assert r_unknown.status_code == 200
                assert "nobody_here@example.com" not in sent_otps

                # Request OTP for User 1
                r_req = await client.post("/api/auth/forgot-password", json={"email": u1_email})
                assert r_req.status_code == 200
                otp_code = sent_otps.get(u1_email)
                assert otp_code and len(otp_code) == 6 and otp_code.isdigit()
                print(f"✓ 6-digit OTP generated and dispatched: {otp_code}")

                # Wrong OTP fails
                wrong_otp = "000000" if otp_code != "000000" else "111111"
                r_wrong = await client.post("/api/auth/verify-otp", json={"email": u1_email, "otp": wrong_otp})
                assert r_wrong.status_code == 400
                print("✓ Wrong OTP properly rejected")

                # Correct OTP logs user in WITHOUT changing password
                r_verify = await client.post("/api/auth/verify-otp", json={"email": u1_email, "otp": otp_code})
                assert r_verify.status_code == 200, f"Verify OTP failed: {r_verify.text}"
                assert r_verify.json()["can_change_password"] is True
                otp_cookie = r_verify.cookies.get("access_token")
                assert otp_cookie is not None
                headers_otp = {"Cookie": f"access_token={otp_cookie}"}

                # Verify session cookie works immediately on /api/auth/me
                r_me = await client.get("/api/auth/me", headers=headers_otp)
                assert r_me.status_code == 200 and r_me.json()["email"] == u1_email
                print("✓ Correct OTP logged user in directly without changing password")

                # Reusing the same OTP must fail
                r_reuse = await client.post("/api/auth/verify-otp", json={"email": u1_email, "otp": otp_code})
                assert r_reuse.status_code == 400
                print("✓ OTP single-use enforcement verified")

                # Old password still works if user skipped changing password
                r_old_login = await client.post("/api/auth/login", json={"email": u1_email, "password": "password123"})
                assert r_old_login.status_code == 200
                print("✓ Existing password still works when user skips password change")

                # Optionally change password during the OTP window
                r_set_pw = await client.post(
                    "/api/auth/set-password",
                    json={"new_password": "new_secure_password_99"},
                    headers=headers_otp,
                )
                assert r_set_pw.status_code == 200, f"Set password failed: {r_set_pw.text}"
                new_cookie = r_set_pw.cookies.get("access_token")
                assert new_cookie is not None

                # Old password no longer works, new password works!
                r_old_fail = await client.post("/api/auth/login", json={"email": u1_email, "password": "password123"})
                assert r_old_fail.status_code == 401
                r_new_ok = await client.post(
                    "/api/auth/login",
                    json={"email": u1_email, "password": "new_secure_password_99"},
                )
                assert r_new_ok.status_code == 200
                print("✓ Optional password update verified (old password invalidated, new password active)")

                # Normal session (without OTP window or current_password) cannot arbitrarily overwrite password
                r_no_window = await client.post(
                    "/api/auth/set-password",
                    json={"new_password": "hacked_password"},
                    headers={"Cookie": f"access_token={new_cookie}"},
                )
                assert r_no_window.status_code == 403
                print("✓ Password change without OTP window or current password properly blocked (403)")

        print("\n🎉 ALL TESTS PASSED SUCCESSFULLY! 🎉")
    finally:
        # Clean up test users (cascades to vocabulary and login_otps)
        if created_emails:
            conn = get_db()
            try:
                with conn:
                    with conn.cursor() as cur:
                        for em in created_emails:
                            cur.execute(adapt_sql("DELETE FROM users WHERE email = ?"), (em,))
            finally:
                conn.close()


if __name__ == "__main__":
    asyncio.run(run_tests())
