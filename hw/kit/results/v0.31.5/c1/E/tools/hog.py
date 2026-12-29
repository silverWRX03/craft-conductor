"""hog.py <processes> <seconds>: keeps that many cores busy, then ends."""
import multiprocessing, sys, time
def burn(seconds):
    end, x = time.time() + seconds, 0
    while time.time() < end: x = (x * 31 + 7) % 1000003
if __name__ == "__main__":
    p = [multiprocessing.Process(target=burn, args=(float(sys.argv[2]),)) for _ in range(int(sys.argv[1]))]
    for x in p: x.start()
    for x in p: x.join()
