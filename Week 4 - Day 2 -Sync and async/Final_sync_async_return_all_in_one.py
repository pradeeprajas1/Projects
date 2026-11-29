import asyncio
import time


# ---------- 1. SYNC: one stove (cook one after another) ----------
def cook_sync(dish, seconds):
    print(f"[SYNC] Start cooking {dish}...")
    time.sleep(seconds)
    print(f"[SYNC] {dish} is ready!")
    return f"{dish} served"


def run_sync():
    print("=== 1. Synchronous Cooking (One Stove) ===")
    start = time.time()
    res1 = cook_sync("rice", 3)
    res2 = cook_sync("vegetables", 2)
    sync_time = round(time.time() - start, 1)
    print(f"Sync Results: {[res1, res2]}")
    print(f"Total Sync Time: {sync_time}s\n")
    return sync_time


# ---------- 2. ASYNC: two stoves (cook at the same time & return values) ----------
async def cook_and_serve(dish, seconds):
    print(f"[ASYNC] Start cooking {dish}...")
    await asyncio.sleep(seconds)
    print(f"[ASYNC] {dish} is ready!")
    return f"{dish} served"


async def run_async():
    print("=== 2. Asynchronous Cooking (Two Stoves + Return Values) ===")
    start = time.time()

    # Tasks return values, and gather gives you all of them in a list (in the same order)
    results = await asyncio.gather(
        cook_and_serve("rice", 3),
        cook_and_serve("vegetables", 2),
    )

    async_time = round(time.time() - start, 1)
    print(f"Async Results: {results}")  # ['rice served', 'vegetables served']
    print(f"Total Async Time: {async_time}s\n")
    return async_time


async def main():
    sync_time = run_sync()
    async_time = await run_async()

    # ---------- 3. Show the difference ----------
    print("=== 3. Sync vs Async Comparison ===")
    print(f"SYNC  (one stove): {sync_time}s")
    print(f"ASYNC (two stoves): {async_time}s")
    print(f"Async saved {round(sync_time - async_time, 1)}s by cooking at the same time!")


if __name__ == "__main__":
    asyncio.run(main())