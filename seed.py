import json
import urllib.error
import urllib.request

# run this once to fill the library with demo data
base = input("API address (press Enter for local): ")
if base == "":
    base = "http://127.0.0.1:8000"
base = base.rstrip("/") + "/v1"
password = input("Admin password: ")


def call(method, path, data=None, token=None):
    body = None
    if data is not None:
        body = json.dumps(data).encode()
    request = urllib.request.Request(base + path, data=body, method=method)
    request.add_header("Content-Type", "application/json")
    if token is not None:
        request.add_header("Authorization", "Bearer " + token)
    try:
        answer = urllib.request.urlopen(request, timeout=90)
        text = answer.read().decode()
        code = answer.status
    except urllib.error.HTTPError as error:
        text = error.read().decode()
        code = error.code
    if text == "":
        return code, {}
    return code, json.loads(text)


# log in
code, result = call("POST", "/auth/token", {"username": "admin", "password": password})
if code != 200:
    print("Login failed, check the address and password")
    raise SystemExit
token = result["accessToken"]
print("Logged in")

# categories
for name in ["Software Engineering", "Databases", "Networking", "Mathematics", "Fiction"]:
    code, result = call("POST", "/categories", {"name": name}, token)
    print("category", name, code)

# authors
for name in ["Robert C. Martin", "Eric Matthes", "Abraham Silberschatz", "Andrew Tanenbaum", "Chinua Achebe"]:
    code, result = call("POST", "/authors", {"name": name}, token)
    print("author", name, code)

# books
books = [
    ["9780132350884", "Clean Code", ["Robert C. Martin"], ["Software Engineering"], 2008, 1],
    ["9781593279288", "Python Crash Course", ["Eric Matthes"], ["Software Engineering"], 2019, 3],
    ["9780078022159", "Database System Concepts", ["Abraham Silberschatz"], ["Databases"], 2019, 2],
    ["9780133594140", "Computer Networks", ["Andrew Tanenbaum"], ["Networking"], 2010, 2],
    ["9780385474542", "Things Fall Apart", ["Chinua Achebe"], ["Fiction"], 1958, 4],
    ["9780134494166", "Clean Architecture", ["Robert C. Martin"], ["Software Engineering"], 2017, 2],
]
for item in books:
    data = {
        "isbn": item[0],
        "title": item[1],
        "authors": item[2],
        "categories": item[3],
        "publishedYear": item[4],
        "totalCopies": item[5],
    }
    code, result = call("POST", "/books", data, token)
    print("book", item[1], code)

# members
members = [
    ["IN13/00233/24", "Ben", "ben@example.com", "student"],
    ["IN13/00234/24", "Dave", "dave@example.com", "student"],
    ["IN13/00235/24", "Dawez", "dawez@example.com", "student"],
]
for item in members:
    data = {"regNo": item[0], "fullName": item[1], "email": item[2], "memberType": item[3]}
    code, result = call("POST", "/members", data, token)
    print("member", item[1], code)

# look up the ids
code, result = call("GET", "/books?pageSize=100", None, token)
book_ids = {}
for book in result["data"]:
    book_ids[book["isbn"]] = book["id"]

code, result = call("GET", "/members?pageSize=100", None, token)
member_ids = {}
for member in result["data"]:
    member_ids[member["regNo"]] = member["id"]

# some borrowing
print()
ben = member_ids["IN13/00233/24"]
dave = member_ids["IN13/00234/24"]
dawez = member_ids["IN13/00235/24"]

code, loan1 = call("POST", "/loans", {"memberId": ben, "bookId": book_ids["9780132350884"]}, token)
print("Ben borrows Clean Code", code)

code, loan2 = call("POST", "/loans", {"memberId": dawez, "bookId": book_ids["9780078022159"]}, token)
print("Dawez borrows Database System Concepts", code)

code, loan3 = call("POST", "/loans", {"memberId": dave, "bookId": book_ids["9781593279288"]}, token)
print("Dave borrows Python Crash Course", code)

code, reservation = call("POST", "/reservations", {"memberId": dave, "bookId": book_ids["9780132350884"]}, token)
print("Dave reserves Clean Code", code)

print()
print("Done. Ids you may need for the demo:")
print("Ben's loan (Clean Code):", loan1.get("id"))
print("Dawez's loan (Database System Concepts):", loan2.get("id"))
print("Dave's loan (Python Crash Course):", loan3.get("id"))
print("Ben member id:", ben)