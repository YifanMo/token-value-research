UNI='0x1f9840a85d5af5bf1d1762f925bdaddc4201f984'
DEAD='0x'+'0'*36+'dead'
FIRE='0x0d5cd355e2abeb8fb1552f56c965b867346d6721'
SIG='0x0143172ff1dd87f3691e870b3fb5616db820278d26d2d16c3e03330a240a6c38'
SWAP='0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67'
MOVE='0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
def ix(l):return int(l['logIndex'],16)
def sig(l):return (l['topics'] or [''])[0]
def addr(w):return '0x'+w[-40:]
def words(s):return [int(s[j:j+64],16) for j in range(2,len(s),64)]
def sn(n):return n-(1<<256) if n>>255 else n
