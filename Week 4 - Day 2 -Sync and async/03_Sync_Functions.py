import time


def cook_one_stove(dish, seconds):
  print(f"Start cooking {dish}...")
  time.sleep(seconds)  # the stove is busy with this dish
  print(f"{dish} is ready!")


start = time.time()

cook_one_stove("rice", 3)  # stove busy for 3s
cook_one_stove("vegetables", 2)  # only now can we start the vegetables

print(f"\nTotal time: {round(time.time() - start, 1)}s (one stove = 3 + 2 = 5s)")