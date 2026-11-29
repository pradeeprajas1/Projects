from pydantic import BaseModel

class User(BaseModel):
    name: str
    age: int
# Step 2: Create a model instance
user = User(name="Pradeep", age=30)
print("Model created!", user)
from pydantic import BaseModel, ValidationError

class User(BaseModel):
    name: str
    age: int

# Step 3: Automatic type conversion ("30" -> 30)
user2 = User(name="Asha", age="30")
print(user2)
print("Age is now a real number:", user2.age + 5)  # 35

# Step 4: Catching bad data ("abc" cannot become an int)
try:
    bad = User(name="Ravi", age="hello")  # "hello" is NOT a number
except ValidationError as e:
    print("Pydantic caught the problem:")
    print(e)
# Step 5: Default Value and Optional Feilds
from typing import Optional
from pydantic import BaseModel

class Product(BaseModel):
    name: str
    price: float
    in_stock: bool = True              # default value
    discount: Optional[float] = None   # optional, can be omitted

p = Product(name="Pen", price=10.5)
print(p)  

#Step 6: Nested Models
from pydantic import BaseModel

class Address(BaseModel):
    city: str
    state: str
    pincode: str

class Person(BaseModel):
    name: str
    address: Address

person = Person(
    name="Meera",
    address={"city": "Chennai", "state": "Tamil Nadu", "pincode": "600001"},
)

print(f"Name: {person.name} | Address: {person.address} | State: {person.address.state}")