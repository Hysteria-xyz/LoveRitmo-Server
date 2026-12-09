"""Generador de numeros aleatorios del cliente (Mersenne Twister), leido del desensamblado.

0x009aca40  inicializa con la semilla: mt[0] = semilla, mt[i] = 69069 * mt[i-1] (32 bits),
            i = 1..623 (la version de 1998 de sgenrand) e indice 624.
0x009acab0  Rand(n): 0 si n == 0; si el indice llega a 624 regenera el estado; devuelve
            genrand() % n (division sin signo).
La regeneracion y el temple son los del MT19937 estandar (N=624, M=397, 0x9908b0df,
0x9d2c5680, 0xefc60000). El servidor envia la semilla en SC_SEND_SEED (71).
"""

N = 624
M = 397
MASK32 = 0xFFFFFFFF
MAG01 = (0, 0x9908B0DF)


class ClientRandom:
    def __init__(self, seed):
        self.mt = [seed & MASK32]
        for _ in range(1, N):
            self.mt.append((69069 * self.mt[-1]) & MASK32)
        self.index = N

    def _regenerate(self):
        mt = self.mt
        for kk in range(N - 1):
            y = (mt[kk] & 0x80000000) | (mt[kk + 1] & 0x7FFFFFFF)
            mt[kk] = mt[(kk + M) % N] ^ (y >> 1) ^ MAG01[y & 1]
        y = (mt[N - 1] & 0x80000000) | (mt[0] & 0x7FFFFFFF)
        mt[N - 1] = mt[M - 1] ^ (y >> 1) ^ MAG01[y & 1]
        self.index = 0

    def next_u32(self):
        if self.index >= N:
            self._regenerate()
        y = self.mt[self.index]
        self.index += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        y ^= y >> 18
        return y & MASK32

    def rand(self, n):
        """Rand(n) del cliente: valor en 0..n-1 (0 si n es 0)."""
        if n == 0:
            return 0
        return self.next_u32() % n
