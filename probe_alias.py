from englishscript import compile_source
s='''A box has a count (number).
There is a box called B whose count is 0.
Let selection be a list of B and B.
For each box in selection at the same time:
  Add 1 to the box's count.
  Let planned be the box's count + 10.
  Wait 1 millisecond.
  Set the box's count to planned.
Say "{B's count}".
'''
out=[]
p=compile_source(s)
p.run(out=out.append,testing=True,simulated=True)
print(out)
