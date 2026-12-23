// Builds two candles from a few prices and joins them. The contracts are in candle.rt.
mod candle;

use candle::{raise_peak, Candle};

fn main() {
    let first = Candle::start(100, 5).add(140, 3).add(90, 2);
    let second = Candle::start(95, 1).add(120, 4);
    let peak = raise_peak(first.high(), second.high());
    let c = first.join(second);
    println!("open {} high {} low {} close {} volume {} peak {}", c.open(), c.high(), c.low(), c.close(), c.volume(), peak);
}
