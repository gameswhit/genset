#!/usr/bin/env python3
"""
CLI Miner for $POW (powsolmeme.com) - Optimized multi-process version
Usage: python3 pow_miner.py <WALLET_ADDRESS> [workers]
"""

import hashlib
import requests
import sys
import time
import os
import random
from multiprocessing import Pool, cpu_count

SERVER = "https://mine.powsolmeme.com"

def sha256hex(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()

def get_challenge(wallet: str) -> dict:
    r = requests.post(f"{SERVER}/api/challenge", json={"wallet": wallet}, timeout=15)
    r.raise_for_status()
    return r.json()

def submit_proof(wallet: str, challenge_id: str, nonce: int) -> dict:
    r = requests.post(f"{SERVER}/api/submit-shares", json={
        "wallet": wallet,
        "challengeId": challenge_id,
        "nonce": nonce
    }, timeout=15)
    r.raise_for_status()
    return r.json()

def worker_solve(args):
    """Worker: search nonces in range [start, start+step, start+2*step, ...]"""
    challenge_id, difficulty, start, step = args
    prefix = "0" * difficulty
    nonce = start
    while True:
        h = hashlib.sha256((challenge_id + str(nonce)).encode()).hexdigest()
        if h.startswith(prefix):
            return nonce
        nonce += step

def solve_parallel(challenge_id: str, difficulty: int, workers: int) -> int:
    """Solve using multiple CPU cores"""
    with Pool(processes=workers) as pool:
        args = [(challenge_id, difficulty, i, workers) for i in range(workers)]
        # Use imap to get first result and cancel rest
        results = pool.imap_unordered(worker_solve, args)
        nonce = next(results)
        pool.terminate()
    return nonce

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 pow_miner.py <SOLANA_WALLET_ADDRESS> [workers]")
        print("Example: python3 pow_miner.py YourWalletAddr...  4")
        sys.exit(1)

    wallet = sys.argv[1]
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else min(cpu_count(), 8)

    print(f"🔨 $POW CLI Miner")
    print(f"👛 Wallet : {wallet}")
    print(f"🌐 Server : {SERVER}")
    print(f"⚙️  Workers: {workers} CPU cores")
    print()

    shares = 0
    accumulated = 0
    retry_delay = 5  # base retry delay in seconds

    # Jitter startup so multiple workers don't all hit the server at the same time
    startup_jitter = random.uniform(0, 3)
    if startup_jitter > 0.5:
        print(f"⏳ Startup jitter: {startup_jitter:.1f}s...")
        time.sleep(startup_jitter)

    while True:
        try:
            # Get challenge
            print("📡 Getting challenge...", end=" ", flush=True)
            challenge = get_challenge(wallet)
            challenge_id = challenge["challengeId"]
            difficulty = challenge["difficulty"]
            print(f"difficulty={difficulty}")
            retry_delay = 5  # reset on success

            # Solve PoW with multiple cores
            print(f"⛏️  Mining (SHA-256 difficulty {difficulty}, {workers} cores)...", end=" ", flush=True)
            start_t = time.time()
            nonce = solve_parallel(challenge_id, difficulty, workers)
            elapsed = time.time() - start_t
            print(f"✓ nonce={nonce} ({elapsed:.2f}s)")

            # Small jitter before submit to stagger workers
            time.sleep(random.uniform(0.1, 0.5))

            # Submit
            print("📤 Submitting...", end=" ", flush=True)
            result = submit_proof(wallet, challenge_id, nonce)
            shares += 1
            accumulated = result.get("accumulated", accumulated)

            if result.get("paid"):
                print(f"\n🎉 PAID! {result.get('amount')} $POW | Session shares: {shares}")
            else:
                need = result.get("need", "?")
                msg = result.get("message", "Mining...")
                print(f"Share #{shares} | Accumulated: {accumulated}/{need} | {msg}")

            emission = result.get("emission")
            if emission:
                print(f"   Era: {emission.get('era')} | {emission.get('sharesNeeded')} shares/payout | {emission.get('rewardTokens')} $POW reward")
            print()

            # Small pause between rounds to reduce server hammering
            time.sleep(random.uniform(0.5, 1.5))

        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else 0
            if status == 429:
                retry_delay = min(retry_delay * 2, 60)  # exponential backoff, max 60s
                jitter = random.uniform(0, retry_delay * 0.3)
                wait = retry_delay + jitter
                print(f"\n⚠️ Rate limited (429) — backing off {wait:.1f}s...")
                time.sleep(wait)
            else:
                print(f"\n⚠️ Network error: {e} — retrying in {retry_delay}s...")
                time.sleep(retry_delay)
        except requests.exceptions.RequestException as e:
            print(f"\n⚠️ Network error: {e} — retrying in {retry_delay}s...")
            time.sleep(retry_delay)
        except KeyboardInterrupt:
            print(f"\n\n🛑 Stopped. Total shares: {shares}")
            sys.exit(0)
        except Exception as e:
            print(f"\n❌ Error: {e} — retrying in 3s...")
            time.sleep(3)

if __name__ == "__main__":
    main()
