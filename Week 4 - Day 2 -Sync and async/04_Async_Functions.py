import asyncio
import time


# ---------- SYNC: one stove (cook one after another) ----------
def cook_sync(dish, seconds):
    time.sleep(seconds)


def run_sync():
    start = time.time()
    cook_sync("rice", 3)
    cook_sync("vegetables", 2)
    return round(time.time() - start, 1)


# ---------- ASYNC: two stoves (cook at the same time) ----------
async def cook_async(dish, seconds):
    await asyncio.sleep(seconds)


async def run_async():
    start = time.time()
    await asyncio.gather(
        cook_async("rice", 3),
        cook_async("vegetables", 2),
    )
    return round(time.time() - start, 1)


async def main():
    sync_time = run_sync()
    async_time = await run_async()

    # ---------- Show the difference ----------
    print(f"SYNC  (one stove): {sync_time}s")
    print(f"ASYNC (two stoves): {async_time}s")
    print(f"Async saved {round(sync_time - async_time, 1)}s by cooking at the same time!")


if __name__ == "__main__":
    asyncio.run(main())