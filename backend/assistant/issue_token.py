from .security import issue_token

if __name__ == "__main__":
    token, digest = issue_token()
    print(f"Caregiver access token (deliver privately): {token}")
    print(f"Server ACCESS_TOKEN_HASHES entry: {digest}")
