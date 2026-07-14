# def main():
#     print("Hello from zephyr!")


# if __name__ == "__main__":
#     main()

import uvicorn

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
