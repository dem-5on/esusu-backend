from supabase_auth.errors import AuthApiError

err = AuthApiError("A user with this email address has already been registered", 422)
print("str(err):", repr(str(err)))
