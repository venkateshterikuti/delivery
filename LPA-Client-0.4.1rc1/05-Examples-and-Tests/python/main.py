import branch, sys, json
n = int(sys.argv[1])
rows = [dict(case=case,member=str(i),roles={"W1":320000+i,"W2":90000+i})
        for case in ("second","first") for i in range(n)]
def run():
    return branch.prepare("first", rows)
result = run()
print(json.dumps(result))
