print("Script is running...")  # Add this line at the start of your script
import time
import pandas as pd
import csv
from iqoptionapi.stable_api import IQ_Option

# Credentials
EMAIL = ""
PASSWORD = ""

# Configurations
CSV_FILE = 'mylog.csv'
CSV_COLUMNS = ['Time', 'Signal', 'Pair', 'Amount', 'Action', 'Result', 'Balance']
PAIR = "USDTHB-OTC"
AMOUNT = 203
INTERVAL = 300  # 5-minute candlesticks (in seconds)
COUNT = 50  # Number of historical candles
EXPIRATION = 5  # Trade expiration in minutes
TRADE_INTERVAL = 60  # Minimum interval between trades in seconds
MAX_DAILY_LOSS = 5000
MAX_DAILY_TRADES = 100000
SIGNAL_THRESHOLD = 2  # Signal threshold for valid trades
ATR_THRESHOLD = 0.002  # Minimum ATR value for valid trades

# Initialize IQOption API
api = IQ_Option(EMAIL, PASSWORD)

# Utility functions
def connect_to_api(api, retries=3):
    """Connect to the IQ Option API."""
    for attempt in range(retries):
        print(f"Attempting to connect to IQ Option... (Attempt {attempt+1})")  # Debugging line
        check, reason = api.connect()
        if check:
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Login successful!")
            return True
        else:
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Login failed: {reason}")
            time.sleep(5)
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Failed to connect after multiple attempts.")
    exit()



def init_csv():
    """Initialize CSV file for logging."""
    try:
        with open(CSV_FILE, mode='x', newline='') as file:
            writer = csv.writer(file)
            writer.writerow(CSV_COLUMNS)
    except FileExistsError:
        pass

def get_historical_data(pair, interval, count):
    """Fetch historical candlestick data."""
    data = api.get_candles(pair, interval, count, time.time())
    df = pd.DataFrame(data)
    df['time'] = pd.to_datetime(df['from'], unit='s')
    df.set_index('time', inplace=True)
    df.rename(columns={'close': 'Close', 'open': 'Open', 'max': 'High', 'min': 'Low'}, inplace=True)
    return df

def calculate_indicators(df):
    """Calculate technical indicators."""
    # RSI
    delta = df['Close'].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=14).mean()
    avg_loss = loss.rolling(window=14).mean()
    rs = avg_gain / avg_loss
    df['RSI'] = 100 - (100 / (1 + rs))

    # Moving Averages
    df['MA_Short'] = df['Close'].rolling(window=9).mean()
    df['MA_Long'] = df['Close'].rolling(window=21).mean()

    # Bollinger Bands
    df['BB_Middle'] = df['Close'].rolling(window=20).mean()
    df['BB_Upper'] = df['BB_Middle'] + 2 * df['Close'].rolling(window=20).std()
    df['BB_Lower'] = df['BB_Middle'] - 2 * df['Close'].rolling(window=20).std()

    # ATR
    df['High-Low'] = df['High'] - df['Low']
    df['High-Close'] = abs(df['High'] - df['Close'].shift(1))
    df['Low-Close'] = abs(df['Low'] - df['Close'].shift(1))
    df['TR'] = df[['High-Low', 'High-Close', 'Low-Close']].max(axis=1)
    df['ATR'] = df['TR'].rolling(window=14).mean()

def combined_strategy(df):
    """Generate trading signals based on multiple indicators."""
    calculate_indicators(df)
    latest = df.iloc[-1]

    signal_scores = {"call": 0, "put": 0}

    # RSI
    if latest['RSI'] < 30:
        signal_scores["call"] += 1
    elif latest['RSI'] > 70:
        signal_scores["put"] += 1

    # Moving Average Crossover
    if latest['MA_Short'] > latest['MA_Long']:
        signal_scores["call"] += 1
    elif latest['MA_Short'] < latest['MA_Long']:
        signal_scores["put"] += 1

    # Bollinger Bands
    if latest['Close'] < latest['BB_Lower']:
        signal_scores["call"] += 1
    elif latest['Close'] > latest['BB_Upper']:
        signal_scores["put"] += 1

    # ATR Filter
    if latest['ATR'] < ATR_THRESHOLD:
        return None

    # Final Signal
    if abs(signal_scores["call"] - signal_scores["put"]) >= SIGNAL_THRESHOLD:
        return "call" if signal_scores["call"] > signal_scores["put"] else "put"
    return None

def place_order(amount, pair, action, expiration):
    """Place a trade order."""
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Placing order: {action.upper()} {amount} on {pair}")
    response, order_id = api.buy(amount, pair, action, expiration)
    if response:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Order placed successfully!")
        return order_id, api.get_balance()
    else:
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Failed to place order.")
        return None, None

def main():
    """Main trading loop."""
    connect_to_api(api)
    # api.change_balance("PRACTICE")  # Switch to REAL or PRACTICE account
    init_csv()

    last_trade_time = 0
    cumulative_loss = 0
    trades_executed = 0

    while True:
        try:
            # Exit if daily limits are reached
            if cumulative_loss >= MAX_DAILY_LOSS or trades_executed >= MAX_DAILY_TRADES:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Daily limits reached. Stopping bot.")
                break

            # Fetch historical data
            df = get_historical_data(PAIR, INTERVAL, COUNT)
            
            # Generate signal
            signal = combined_strategy(df)
            
            # Print signal to the console every 10 seconds
            if signal:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Signal detected: {signal.upper()} for {PAIR}")
            else:
                print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - No valid signal detected.")

            # Trade only if the trade interval has passed
            current_time = time.time()
            if current_time - last_trade_time >= TRADE_INTERVAL and signal:
                order_id, balance = place_order(AMOUNT, PAIR, signal, EXPIRATION)
                if order_id:
                    # Wait for the trade to settle
                    time.sleep(EXPIRATION * 60)
                    result = 'TRADE WIN' if api.check_win_v3(order_id) >= 0 else 'TRADE LOSE'
                    with open(CSV_FILE, mode='a', newline='') as file:
                        writer = csv.writer(file)
                        writer.writerow([time.strftime('%Y-%m-%d %H:%M:%S'), signal, PAIR, AMOUNT, signal.upper(), result, balance])

                    trades_executed += 1
                    if result == 'TRADE LOSE':
                        cumulative_loss += AMOUNT

                # Update the last trade time
                last_trade_time = current_time

            # Delay for 10 seconds to refresh signals
            time.sleep(10)

        except Exception as e:
            print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} - Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()
