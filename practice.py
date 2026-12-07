import random

def select_questions(pool,mode,count):
    if mode=="只出錯題":
        pool=[r for r in pool if r[-1]]
    if not pool:
        raise ValueError("目前選取的試卷沒有符合條件的題目。")
    random.shuffle(pool)
    if mode=="針對性出題":
        pool.sort(key=lambda r:r[-1],reverse=True)
    return pool[:count]
