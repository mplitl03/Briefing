import os
from streamlit.testing.v1 import AppTest

def test_app_compilation_and_run():
    app_path = os.path.join(os.path.dirname(__file__), "..", "app.py")
    at = AppTest.from_file(app_path)
    at.run(timeout=20)
    assert not at.exception, f"App execution failed: {at.exception}"

if __name__ == "__main__":
    test_app_compilation_and_run()
    print("All tests passed!")
