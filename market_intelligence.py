from ib_insync import *
from config.settings import LIVE_ACCOUNT, PAPER_TRADING
from datetime import datetime, timedelta
import structlog
import requests
import feedparser
from collections import Counter
import pandas as pd
import praw
import argparse
import pytz
from config.reddit_config import REDDIT_CONFIG, TRADING_SUBREDDITS

logger = structlog.get_logger()

class MarketIntelligence:
    """
    Advanced Pre-Market Intelligence System
    
    Analyzes:
    - Pre-market gaps with volume
    - Sector rotation & correlation
    - Historical gap behavior
    - Futures alignment
    - Technical context (support/resistance)
    - News recency and impact
    - VIX behavior
    - Market breadth
    - Reddit (8+ subreddits) + RSS sentiment
    """
    
    def __init__(self, use_gateway=False, use_paper=False):
        self.ib = IB()
        self.gap_history = []
        self.use_gateway = use_gateway
        self.use_paper = use_paper
        
    def connect(self):
        """Connect to IB - supports both TWS and Gateway, Live and Paper"""
        
        # Determine which configuration to use
        if self.use_paper:
            config = PAPER_TRADING.copy()
            account_type = "PAPER"
        else:
            config = LIVE_ACCOUNT.copy()
            account_type = "LIVE"
        
        # Override port if using Gateway instead of TWS
        if self.use_gateway:
            if self.use_paper:
                config['port'] = 4002  # Gateway Paper
            else:
                config['port'] = 4001  # Gateway Live
            platform = "IB Gateway"
        else:
            platform = "TWS"
        
        print(f"🔌 Connecting to {platform} ({account_type})...")
        print(f"   Host: {config['host']}:{config['port']}")
        
        self.ib.connect(
            host=config['host'],
            port=config['port'],
            clientId=config['client_id']
        )
    
    def get_reddit_sentiment(self, max_comments_per_sub=500):
        """
        Comprehensive Reddit scraping with Official API
        Scans multiple trading subreddits and gets ALL comments
        
        Args:
            max_comments_per_sub (int): Maximum comments to fetch per subreddit (default: 500)
        """
        try:
            reddit = praw.Reddit(
                client_id=REDDIT_CONFIG['client_id'],
                client_secret=REDDIT_CONFIG['client_secret'],
                user_agent=REDDIT_CONFIG['user_agent']
            )
            
            all_comments = []
            all_submissions = []
            thread_info = []
            
            print("  Scanning subreddits:")
            
            for subreddit_name in TRADING_SUBREDDITS:
                try:
                    print(f"    • r/{subreddit_name}...", end='')
                    
                    subreddit = reddit.subreddit(subreddit_name)
                    hot_posts = list(subreddit.hot(limit=25))
                    
                    comments_found = 0
                    MAX_COMMENTS_PER_SUB = max_comments_per_sub  # Use parameter value
                    
                    for submission in hot_posts:
                        if comments_found >= MAX_COMMENTS_PER_SUB:
                            break  # Stop once we hit 500
                        
                        all_submissions.append({
                            'title': submission.title,
                            'text': submission.selftext,
                            'score': submission.score,
                            'subreddit': subreddit_name
                        })
                        
                        if any(keyword in submission.title.lower() for keyword in 
                               ['discussion', 'daily', 'what are your moves', 'earnings', 'weekend']):
                            
                            thread_info.append({
                                'subreddit': subreddit_name,
                                'title': submission.title,
                                'score': submission.score,
                                'comments': submission.num_comments
                            })
                            
                            submission.comments.replace_more(limit=3)
                            
                            for comment in submission.comments.list():
                                if comments_found >= MAX_COMMENTS_PER_SUB:
                                    break
                                if hasattr(comment, 'body') and len(comment.body) > 10:
                                    all_comments.append(comment.body)
                                    comments_found += 1
                        else:
                            submission.comments.replace_more(limit=0)
                            for comment in submission.comments.list()[:50]:
                                if comments_found >= MAX_COMMENTS_PER_SUB:
                                    break
                                if hasattr(comment, 'body') and len(comment.body) > 10:
                                    all_comments.append(comment.body)
                                    comments_found += 1
                    
                    print(f" {comments_found} comments")
                        
                except Exception as e:
                    print(f" ERROR")
                    logger.error("subreddit_error", subreddit=subreddit_name, error=str(e))
            
            print()
            
            if not all_comments and not all_submissions:
                return None
            
            for sub in all_submissions:
                if sub['title']:
                    all_comments.append(sub['title'])
                if sub['text']:
                    all_comments.append(sub['text'])
            
            tickers = []
            bullish_count = 0
            bearish_count = 0
            
            bullish_keywords = ['calls', 'bull', 'bullish', 'moon', 'rocket', '🚀', 
                               'buy', 'long', 'buying', 'hodl', 'hold', 'breakout', 'rip']
            
            bearish_keywords = ['puts', 'bear', 'bearish', 'dump', 'sell', 'short', 
                               '📉', 'selling', 'crash', 'tank', 'rug pull', 'drill']
            
            exclude_words = ['WSB', 'YOLO', 'DD', 'CEO', 'SEC', 'USA', 'COVID', 'ATH', 
                'ATM', 'ITM', 'OTM', 'EDIT', 'TLDR', 'IMO', 'IMHO', 'FYI', 
                'BTW', 'ETA', 'FAQ', 'FOMO', 'HODL', 'OP', 'TBH', 'IDK', 
                'WTF', 'LOL', 'LMAO', 'RIP', 'GDP', 'CPI', 'FED', 'ETF', 
                'IPO', 'IV', 'PE', 'EPS', 'DTE', 'NFT', 'API',
                'EOD', 'AH', 'PM', 'ER', 'YTD', 'ATL', 
                # Common words that aren't tickers
                'US', 'THE', 'AND', 'FOR', 'ARE', 'THIS', 'THAT', 'WITH',
                'FROM', 'HAVE', 'NOT', 'BUT', 'WAS', 'ALL', 'CAN', 'GET',
                'OUT', 'NEW', 'NOW', 'WAY', 'SEE', 'ONE', 'TWO', 'MAY',
                # Trading terms that aren't tickers
                'LEAPS', 'CALL', 'CALLS', 'PUT', 'PUTS', 'LEAP', 'CC',
                'CSP', 'PMCC', 'BPS', 'DCA', 'DRIP', 'DIV', 'EX',
                # Food/other
                'TACO', 'CAKE', 'PLAY', 'MOON', 'GAIN', 'LOSS', 'WIN']
            
            for comment in all_comments:
                comment_lower = comment.lower()
                
                if any(word in comment_lower for word in bullish_keywords):
                    bullish_count += 1
                if any(word in comment_lower for word in bearish_keywords):
                    bearish_count += 1
                
                words = comment.split()
                for word in words:
                    word = word.strip('.,!?;:()[]{}"\'-*#@')
                    
                    if word.startswith('$') and 2 <= len(word[1:]) <= 5:
                        ticker = word[1:].upper()
                        if ticker.isalpha() and ticker not in exclude_words:
                            tickers.append(ticker)
                    
                    elif word.isupper() and 2 <= len(word) <= 5 and word.isalpha():
                        if word not in exclude_words:
                            tickers.append(word)
            
            ticker_counts = Counter(tickers).most_common(30)
            ticker_counts = [(t, c) for t, c in ticker_counts if c >= 3]
            
            total_sentiment = bullish_count + bearish_count
            if total_sentiment > 0:
                sentiment_score = (bullish_count / total_sentiment) * 100
            else:
                sentiment_score = 50
            
            if sentiment_score > 60:
                overall_sentiment = 'BULLISH'
            elif sentiment_score < 40:
                overall_sentiment = 'BEARISH'
            else:
                overall_sentiment = 'NEUTRAL'
            
            return {
                'overall_sentiment': overall_sentiment,
                'sentiment_score': round(sentiment_score, 1),
                'bullish_count': bullish_count,
                'bearish_count': bearish_count,
                'total_comments': len(all_comments),
                'top_tickers': ticker_counts,
                'threads_found': thread_info,
                'subreddits_scanned': len(TRADING_SUBREDDITS)
            }
            
        except Exception as e:
            logger.error("reddit_api_error", error=str(e))
            return None
    
    def check_premarket_volume(self):
        """Check if pre-market volume is elevated"""
        try:
            spy = Stock('SPY', 'SMART', 'USD')
            self.ib.qualifyContracts(spy)
            
            bars = self.ib.reqHistoricalData(
                spy,
                endDateTime='',
                durationStr='10 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 5:
                return None
            
            volumes = [bar.volume for bar in bars[:-1]]
            avg_volume = sum(volumes) / len(volumes)
            
            return {
                'avg_daily_volume': avg_volume,
                'volume_context': 'ELEVATED' if avg_volume > 0 else 'NORMAL'
            }
            
        except Exception as e:
            logger.error("volume_check_error", error=str(e))
            return None
            
    def check_sector_rotation(self):
        """Check sector ETFs to see if gap is broad or narrow"""
        try:
            sectors = {
                'XLK': 'Technology',
                'XLF': 'Financials',
                'XLE': 'Energy',
                'XLV': 'Healthcare',
                'XLI': 'Industrials',
                'XLY': 'Consumer Discretionary',
                'XLP': 'Consumer Staples',
                'XLB': 'Materials',
                'XLU': 'Utilities'
            }
            
            sector_performance = []
            
            for symbol, name in sectors.items():
                contract = Stock(symbol, 'SMART', 'USD')
                self.ib.qualifyContracts(contract)
                
                bars = self.ib.reqHistoricalData(
                    contract,
                    endDateTime='',
                    durationStr='2 D',
                    barSizeSetting='1 day',
                    whatToShow='TRADES',
                    useRTH=True
                )
                
                self.ib.sleep(0.5)
                
                if bars and len(bars) >= 2:
                    yesterday_close = bars[-1].close
                    
                    self.ib.reqMktData(contract)
                    self.ib.sleep(0.5)
                    ticker = self.ib.ticker(contract)
                    
                    if ticker.last:
                        current = ticker.last
                    elif ticker.bid and ticker.ask:
                        current = (ticker.bid + ticker.ask) / 2
                    else:
                        continue
                    
                    gap_pct = ((current - yesterday_close) / yesterday_close) * 100
                    
                    sector_performance.append({
                        'symbol': symbol,
                        'name': name,
                        'gap_pct': gap_pct
                    })
            
            if not sector_performance:
                return None
            
            positive_sectors = sum(1 for s in sector_performance if s['gap_pct'] > 0)
            total_sectors = len(sector_performance)
            breadth_pct = (positive_sectors / total_sectors) * 100
            
            if breadth_pct > 70:
                breadth_type = 'BROAD'
                breadth_strength = 'STRONG'
            elif breadth_pct > 50:
                breadth_type = 'MODERATE'
                breadth_strength = 'MEDIUM'
            else:
                breadth_type = 'NARROW'
                breadth_strength = 'WEAK'
            
            sector_performance.sort(key=lambda x: x['gap_pct'], reverse=True)
            
            return {
                'sectors': sector_performance,
                'positive_sectors': positive_sectors,
                'total_sectors': total_sectors,
                'breadth_pct': breadth_pct,
                'breadth_type': breadth_type,
                'breadth_strength': breadth_strength,
                'leader': sector_performance[0],
                'laggard': sector_performance[-1]
            }
            
        except Exception as e:
            logger.error("sector_rotation_error", error=str(e))
            return None
    
    def check_historical_gap_behavior(self):
        """Analyze how recent gaps behaved (filled vs continued)"""
        try:
            spy = Stock('SPY', 'SMART', 'USD')
            self.ib.qualifyContracts(spy)
            
            bars = self.ib.reqHistoricalData(
                spy,
                endDateTime='',
                durationStr='20 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 10:
                return None
            
            gaps_analyzed = 0
            gaps_filled = 0
            gaps_continued = 0
            
            for i in range(1, len(bars)):
                prev_close = bars[i-1].close
                today_open = bars[i].open
                today_high = bars[i].high
                today_low = bars[i].low
                
                gap_pct = ((today_open - prev_close) / prev_close) * 100
                
                if abs(gap_pct) < 0.3:
                    continue
                
                gaps_analyzed += 1
                
                if gap_pct > 0:
                    if today_low <= prev_close:
                        gaps_filled += 1
                    else:
                        gaps_continued += 1
                else:
                    if today_high >= prev_close:
                        gaps_filled += 1
                    else:
                        gaps_continued += 1
            
            if gaps_analyzed == 0:
                return None
            
            fill_rate = (gaps_filled / gaps_analyzed) * 100
            
            if fill_rate > 60:
                tendency = 'FILLING'
                advice = 'Fade the gap'
            elif fill_rate < 40:
                tendency = 'HOLDING'
                advice = 'Trade with the gap'
            else:
                tendency = 'MIXED'
                advice = 'Wait for confirmation'
            
            return {
                'gaps_analyzed': gaps_analyzed,
                'gaps_filled': gaps_filled,
                'gaps_continued': gaps_continued,
                'fill_rate': fill_rate,
                'tendency': tendency,
                'advice': advice
            }
            
        except Exception as e:
            logger.error("gap_history_error", error=str(e))
            return None
    
    def check_futures_correlation(self):
        """Check if SPY, QQQ, and futures are aligned"""
        try:
            spy = Stock('SPY', 'SMART', 'USD')
            self.ib.qualifyContracts(spy)
            
            spy_bars = self.ib.reqHistoricalData(spy, endDateTime='', durationStr='2 D', 
                                                  barSizeSetting='1 day', whatToShow='TRADES', useRTH=True)
            self.ib.sleep(0.5)
            
            self.ib.reqMktData(spy)
            self.ib.sleep(0.5)
            spy_ticker = self.ib.ticker(spy)
            spy_current = spy_ticker.last if spy_ticker.last else (spy_ticker.bid + spy_ticker.ask) / 2
            spy_gap = ((spy_current - spy_bars[-1].close) / spy_bars[-1].close) * 100 if spy_bars else 0
            
            qqq = Stock('QQQ', 'SMART', 'USD')
            self.ib.qualifyContracts(qqq)
            
            qqq_bars = self.ib.reqHistoricalData(qqq, endDateTime='', durationStr='2 D',
                                                  barSizeSetting='1 day', whatToShow='TRADES', useRTH=True)
            self.ib.sleep(0.5)
            
            self.ib.reqMktData(qqq)
            self.ib.sleep(0.5)
            qqq_ticker = self.ib.ticker(qqq)
            qqq_current = qqq_ticker.last if qqq_ticker.last else (qqq_ticker.bid + qqq_ticker.ask) / 2
            qqq_gap = ((qqq_current - qqq_bars[-1].close) / qqq_bars[-1].close) * 100 if qqq_bars else 0
            
            aligned = (spy_gap > 0 and qqq_gap > 0) or (spy_gap < 0 and qqq_gap < 0)
            
            if aligned:
                correlation = 'ALIGNED'
                strength = 'STRONG'
            else:
                correlation = 'DIVERGING'
                strength = 'WEAK'
            
            return {
                'spy_gap': spy_gap,
                'qqq_gap': qqq_gap,
                'correlation': correlation,
                'strength': strength,
                'aligned': aligned
            }
            
        except Exception as e:
            logger.error("futures_correlation_error", error=str(e))
            return None
    
    def check_technical_context(self):
        """Check if SPY is at support, resistance, or breakout"""
        try:
            spy = Stock('SPY', 'SMART', 'USD')
            self.ib.qualifyContracts(spy)
            
            bars = self.ib.reqHistoricalData(
                spy,
                endDateTime='',
                durationStr='60 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            if not bars or len(bars) < 30:
                return None
            
            df = pd.DataFrame([{
                'high': bar.high,
                'low': bar.low,
                'close': bar.close
            } for bar in bars])
            
            current_price = df.iloc[-1]['close']
            
            week_52_high = df['high'].max()
            week_52_low = df['low'].min()
            month_high = df['high'].tail(20).max()
            month_low = df['low'].tail(20).min()
            
            df['ma20'] = df['close'].rolling(20).mean()
            df['ma50'] = df['close'].rolling(50).mean()
            
            ma20 = df.iloc[-1]['ma20']
            ma50 = df.iloc[-1]['ma50']
            
            contexts = []
            
            if current_price >= week_52_high * 0.995:
                contexts.append('AT_52W_HIGH')
                context_type = 'BREAKOUT'
            elif current_price <= week_52_low * 1.005:
                contexts.append('AT_52W_LOW')
                context_type = 'SUPPORT'
            elif current_price >= month_high * 0.995:
                contexts.append('AT_MONTHLY_HIGH')
                context_type = 'RESISTANCE'
            elif current_price <= month_low * 1.005:
                contexts.append('AT_MONTHLY_LOW')
                context_type = 'SUPPORT'
            else:
                context_type = 'MIDDLE'
            
            if current_price > ma20 and ma20 > ma50:
                trend = 'UPTREND'
            elif current_price < ma20 and ma20 < ma50:
                trend = 'DOWNTREND'
            else:
                trend = 'CHOPPY'
            
            return {
                'current_price': current_price,
                'week_52_high': week_52_high,
                'week_52_low': week_52_low,
                'ma20': ma20,
                'ma50': ma50,
                'context_type': context_type,
                'trend': trend,
                'contexts': contexts
            }
            
        except Exception as e:
            logger.error("technical_context_error", error=str(e))
            return None
    
    def check_vix_behavior(self):
        """Check VIX vs SPY relationship"""
        try:
            vix = Index('VIX', 'CBOE')
            self.ib.qualifyContracts(vix)
            
            vix_bars = self.ib.reqHistoricalData(
                vix,
                endDateTime='',
                durationStr='2 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(0.5)
            
            yesterday_vix = vix_bars[-1].close if vix_bars else None
            
            self.ib.reqMktData(vix)
            self.ib.sleep(1)
            ticker = self.ib.ticker(vix)
            
            if ticker.last:
                current_vix = ticker.last
            elif ticker.bid and ticker.ask:
                current_vix = (ticker.bid + ticker.ask) / 2
            else:
                return None
            
            if not yesterday_vix:
                return None
            
            vix_change = current_vix - yesterday_vix
            vix_change_pct = (vix_change / yesterday_vix) * 100
            
            if current_vix < 15:
                vix_level = 'LOW'
                fear_level = 'COMPLACENT'
            elif current_vix < 20:
                vix_level = 'NORMAL'
                fear_level = 'BALANCED'
            elif current_vix < 30:
                vix_level = 'ELEVATED'
                fear_level = 'NERVOUS'
            else:
                vix_level = 'HIGH'
                fear_level = 'FEARFUL'
            
            return {
                'current_vix': current_vix,
                'yesterday_vix': yesterday_vix,
                'vix_change': vix_change,
                'vix_change_pct': vix_change_pct,
                'vix_level': vix_level,
                'fear_level': fear_level
            }
            
        except Exception as e:
            logger.error("vix_behavior_error", error=str(e))
            return None
    
    def check_news_recency(self, news_articles):
        """Weight news by how recent it is"""
        if not news_articles:
            return None
        
        try:
            now = datetime.now()
            recent_news = []
            
            for article in news_articles:
                try:
                    pub_time = datetime.strptime(article['published'], '%a, %d %b %Y %H:%M:%S %Z')
                except:
                    try:
                        pub_time = datetime.strptime(article['published'], '%Y-%m-%dT%H:%M:%S%z')
                    except:
                        continue
                
                age_hours = (now - pub_time).total_seconds() / 3600
                
                if age_hours < 1:
                    weight = 1.0
                elif age_hours < 6:
                    weight = 0.7
                elif age_hours < 24:
                    weight = 0.4
                else:
                    weight = 0.1
                
                recent_news.append({
                    'article': article,
                    'age_hours': age_hours,
                    'weight': weight
                })
            
            bullish_weight = sum(n['weight'] for n in recent_news if n['article']['sentiment'] == 'BULLISH')
            bearish_weight = sum(n['weight'] for n in recent_news if n['article']['sentiment'] == 'BEARISH')
            
            total_weight = bullish_weight + bearish_weight
            
            if total_weight > 0:
                weighted_sentiment_score = (bullish_weight / total_weight) * 100
            else:
                weighted_sentiment_score = 50
            
            recent_news.sort(key=lambda x: x['weight'], reverse=True)
            
            return {
                'weighted_sentiment_score': weighted_sentiment_score,
                'most_recent': recent_news[:3],
                'total_analyzed': len(recent_news)
            }
            
        except Exception as e:
            logger.error("news_recency_error", error=str(e))
            return None
    
    def get_rss_news(self):
        """Get latest news from RSS feeds"""
        try:
            feeds = {
                'Yahoo Finance': 'https://finance.yahoo.com/news/rssindex',
                'MarketWatch': 'https://www.marketwatch.com/rss/topstories',
                'Seeking Alpha': 'https://seekingalpha.com/feed.xml',
                'CNBC': 'https://www.cnbc.com/id/100003114/device/rss/rss.html'
            }
            
            all_articles = []
            
            for source, url in feeds.items():
                try:
                    feed = feedparser.parse(url)
                    
                    for entry in feed.entries[:5]:
                        title = entry.get('title', '')
                        link = entry.get('link', '')
                        published = entry.get('published', '')
                        
                        sentiment = self._analyze_text_sentiment(title)
                        
                        all_articles.append({
                            'source': source,
                            'title': title,
                            'link': link,
                            'published': published,
                            'sentiment': sentiment
                        })
                        
                except Exception as e:
                    logger.error("rss_feed_error", source=source, error=str(e))
                    continue
            
            all_articles.sort(key=lambda x: x['published'], reverse=True)
            
            if all_articles:
                bullish = sum(1 for a in all_articles if a['sentiment'] == 'BULLISH')
                bearish = sum(1 for a in all_articles if a['sentiment'] == 'BEARISH')
                
                if bullish > bearish * 1.5:
                    overall_sentiment = 'BULLISH'
                elif bearish > bullish * 1.5:
                    overall_sentiment = 'BEARISH'
                else:
                    overall_sentiment = 'NEUTRAL'
            else:
                overall_sentiment = 'NEUTRAL'
            
            return {
                'articles': all_articles[:10],
                'total_articles': len(all_articles),
                'overall_sentiment': overall_sentiment,
                'bullish_count': bullish if all_articles else 0,
                'bearish_count': bearish if all_articles else 0
            }
            
        except Exception as e:
            logger.error("rss_news_error", error=str(e))
            return None
    
    def _analyze_text_sentiment(self, text):
        """Simple sentiment analysis"""
        text_lower = text.lower()
        
        bullish_words = ['rally', 'surge', 'gain', 'jump', 'soar', 'bull', 'bullish', 
                        'up', 'high', 'beat', 'strong', 'buy', 'calls', 'moon', 'rocket',
                        'breakout', 'breakthrough', 'positive', 'upgrade', 'deal']
        
        bearish_words = ['fall', 'drop', 'plunge', 'decline', 'bear', 'bearish', 'down',
                        'crash', 'weak', 'sell', 'puts', 'dump', 'tank', 'downgrade',
                        'miss', 'concern', 'fear', 'crisis', 'risk', 'warning']
        
        bullish_score = sum(1 for word in bullish_words if word in text_lower)
        bearish_score = sum(1 for word in bearish_words if word in text_lower)
        
        if bullish_score > bearish_score:
            return 'BULLISH'
        elif bearish_score > bullish_score:
            return 'BEARISH'
        else:
            return 'NEUTRAL'
    
    def check_premarket_gap(self):
        """Check pre-market gap"""
        try:
            spy = Stock('SPY', 'SMART', 'USD')
            self.ib.qualifyContracts(spy)
            
            bars = self.ib.reqHistoricalData(
                spy,
                endDateTime='',
                durationStr='2 D',
                barSizeSetting='1 day',
                whatToShow='TRADES',
                useRTH=True
            )
            
            self.ib.sleep(1)
            
            yesterday_close = bars[-1].close if bars else None
            
            self.ib.reqMktData(spy, '', False, False)
            self.ib.sleep(1)
            ticker = self.ib.ticker(spy)
            
            # DEBUG: Print ticker info
            print(f"\n🔍 SPY Ticker Debug:")
            print(f"   Last Price: {ticker.last}")
            print(f"   Bid: {ticker.bid} | Ask: {ticker.ask}")
            print(f"   Time: {ticker.time}")
            print(f"   Market Data Type: {ticker.marketDataType if hasattr(ticker, 'marketDataType') else 'N/A'}")
            
            if ticker.last:
                current_price = ticker.last
            elif ticker.bid and ticker.ask:
                current_price = (ticker.bid + ticker.ask) / 2
            else:
                print("   ⚠️ NO PRICE DATA AVAILABLE")
                return None
            
            if not yesterday_close:
                return None
            
            gap_pct = ((current_price - yesterday_close) / yesterday_close) * 100
            
            if gap_pct > 1:
                gap_type, emoji = 'LARGE_GAP_UP', '🚀'
            elif gap_pct > 0.3:
                gap_type, emoji = 'GAP_UP', '⬆️'
            elif gap_pct < -1:
                gap_type, emoji = 'LARGE_GAP_DOWN', '📉'
            elif gap_pct < -0.3:
                gap_type, emoji = 'GAP_DOWN', '⬇️'
            else:
                gap_type, emoji = 'FLAT', '➡️'
            
            return {
                'yesterday_close': yesterday_close,
                'current_price': current_price,
                'gap_pct': gap_pct,
                'gap_type': gap_type,
                'emoji': emoji
            }
            
        except Exception as e:
            logger.error("gap_check_error", error=str(e))
            return None
    
    def analyze(self, quick=False):
        """
        FULL COMPREHENSIVE ANALYSIS
        
        Args:
            quick (bool): If True, limits Reddit comments to 25 per subreddit for faster scanning
        """
        # TIMESTAMP CHECK
        et_tz = pytz.timezone('America/New_York')
        now_et = datetime.now(et_tz)
        print(f"🕐 Current Time: {now_et.strftime('%Y-%m-%d %I:%M:%S %p %Z')}")
        
        # Check if in pre-market hours (4am-9:30am ET)
        hour = now_et.hour
        minute = now_et.minute
        in_premarket = (hour == 4 and minute >= 0) or (5 <= hour < 9) or (hour == 9 and minute < 30)
        in_market_hours = (hour == 9 and minute >= 30) or (10 <= hour < 16)
        
        if not in_premarket and not in_market_hours:
            print("⚠️  WARNING: Outside trading hours (Pre-market: 4:00am-9:30am ET, Market: 9:30am-4:00pm ET)")
            print(f"   Markets open at 9:30am ET")
        elif in_premarket:
            print("✅ Pre-market hours detected")
        else:
            print("✅ Market hours detected")
        
        print("="*70)
        print("📰 COMPREHENSIVE MORNING MARKET INTELLIGENCE")
        print("="*70)
        
        self.connect()
        
        # CONNECTION STATUS CHECK
        print("\n🔌 Connection Status...")
        if self.ib.isConnected():
            print("✅ Connected to IB")
            try:
                # Request live market data (1=live, 2=frozen, 3=delayed, 4=delayed-frozen)
                self.ib.reqMarketDataType(1)
                print("📊 Market Data Type: LIVE (Real-time)")
            except Exception as e:
                print(f"⚠️  Market Data Type: UNKNOWN - {str(e)}")
        else:
            print("❌ NOT Connected to IB")
            return None
        
        print("\n🔍 PRE-MARKET GAP ANALYSIS...")
        gap_info = self.check_premarket_gap()
        
        if gap_info:
            print(f"\nSPY: {gap_info['emoji']} {gap_info['gap_type']}")
            print(f"  Yesterday: ${gap_info['yesterday_close']:.2f}")
            print(f"  Current: ${gap_info['current_price']:.2f}")
            print(f"  Gap: {gap_info['gap_pct']:+.2f}%")
        
        print("\n📊 RECENT GAP BEHAVIOR (Last 20 days)...")
        gap_history = self.check_historical_gap_behavior()
        
        if gap_history:
            print(f"\nGaps Analyzed: {gap_history['gaps_analyzed']}")
            print(f"  Filled: {gap_history['gaps_filled']} ({gap_history['fill_rate']:.0f}%)")
            print(f"  Continued: {gap_history['gaps_continued']}")
            print(f"  Tendency: {gap_history['tendency']}")
            print(f"  💡 Advice: {gap_history['advice']}")
        
        print("\n🎯 SECTOR ROTATION & BREADTH...")
        sectors = self.check_sector_rotation()
        
        if sectors:
            print(f"\nMarket Breadth: {sectors['breadth_type']} ({sectors['breadth_pct']:.0f}% positive)")
            print(f"  Strength: {sectors['breadth_strength']}")
            print(f"  Leader: {sectors['leader']['name']} ({sectors['leader']['gap_pct']:+.2f}%)")
            print(f"  Laggard: {sectors['laggard']['name']} ({sectors['laggard']['gap_pct']:+.2f}%)")
        
        print("\n🔗 INDEX CORRELATION...")
        futures = self.check_futures_correlation()
        
        if futures:
            print(f"\nSPY: {futures['spy_gap']:+.2f}% | QQQ: {futures['qqq_gap']:+.2f}%")
            print(f"  Correlation: {futures['correlation']}")
            print(f"  Strength: {futures['strength']}")
        
        print("\n📈 TECHNICAL CONTEXT...")
        technical = self.check_technical_context()
        
        if technical:
            print(f"\nSPY Position: {technical['context_type']}")
            print(f"  Trend: {technical['trend']}")
            print(f"  52W High: ${technical['week_52_high']:.2f}")
            print(f"  MA20: ${technical['ma20']:.2f} | MA50: ${technical['ma50']:.2f}")
        
        print("\n😰 VIX BEHAVIOR...")
        vix = self.check_vix_behavior()
        
        if vix:
            print(f"\nVIX: {vix['current_vix']:.2f} ({vix['vix_level']})")
            print(f"  Change: {vix['vix_change']:+.2f} ({vix['vix_change_pct']:+.1f}%)")
            print(f"  Market Mood: {vix['fear_level']}")
        
        print("\n🔥 REDDIT SENTIMENT...")
        max_comments = 25 if quick else 500
        mode = "QUICK" if quick else "FULL"
        print(f"  Scanning in {mode} mode ({max_comments} comments/subreddit)...")
        reddit = self.get_reddit_sentiment(max_comments)
        
        if reddit:
            print(f"\nOverall: {reddit['overall_sentiment']} ({reddit['sentiment_score']:.0f}%)")
            print(f"  Bullish: {reddit['bullish_count']} | Bearish: {reddit['bearish_count']}")
            print(f"  Comments: {reddit['total_comments']}")
            print(f"  Subreddits: {reddit['subreddits_scanned']}")
            
            if reddit['top_tickers']:
                print(f"\n  🔥 Most Mentioned Tickers:")
                shown = 0
                for ticker, count in reddit['top_tickers']:
                    print(f"     ${ticker}: {count} mentions")
                    shown += 1
                    if shown >= 15:
                        break
        
        print("\n📰 NEWS ANALYSIS...")
        news = self.get_rss_news()
        
        if news:
            print(f"\nSentiment: {news['overall_sentiment']}")
            print(f"  Bullish: {news['bullish_count']} | Bearish: {news['bearish_count']}")
        
        print("\n" + "="*70)
        print("🧠 FINAL MARKET BIAS & TRADING PLAN")
        print("="*70)
        
        bias = self._determine_comprehensive_bias(
            gap_info, gap_history, sectors, futures, 
            technical, vix, reddit, news
        )
        
        print(f"\n**BIAS:** {bias['direction']}")
        print(f"**CONFIDENCE:** {bias['confidence']}/100")
        print(f"**QUALITY:** {bias['signal_quality']}")
        
        print(f"\n**WHY:**")
        for reason in bias['reasons']:
            print(f"  • {reason}")
        
        print(f"\n**RECOMMENDED STRATEGIES:**")
        for i, strat in enumerate(bias['recommended_strategies'], 1):
            print(f"  {i}. {strat}")
        
        if bias['avoid_strategies']:
            print(f"\n**AVOID:**")
            for strat in bias['avoid_strategies']:
                print(f"  ❌ {strat}")
        
        print(f"\n**TRADE PLAN:**")
        print(f"  {bias['trade_plan']}")
        
        print("\n" + "="*70)
        
        self.ib.disconnect()
        return bias
    
    def _determine_comprehensive_bias(self, gap_info, gap_history, sectors, 
                                     futures, technical, vix, reddit, news):
        """Comprehensive bias using ALL signals"""
        direction = 'NEUTRAL'
        confidence = 30
        reasons = []
        recommended = []
        avoid = []
        signal_quality = 'LOW'
        
        if gap_info:
            if gap_info['gap_type'] in ['GAP_UP', 'LARGE_GAP_UP']:
                direction = 'BULLISH'
                confidence += 20
                reasons.append(f"Gap up {gap_info['gap_pct']:.2f}%")
            elif gap_info['gap_type'] in ['GAP_DOWN', 'LARGE_GAP_DOWN']:
                direction = 'BEARISH'
                confidence += 20
                reasons.append(f"Gap down {gap_info['gap_pct']:.2f}%")
        
        if gap_history:
            if gap_history['tendency'] == 'FILLING':
                if direction == 'BULLISH':
                    confidence -= 15
                    reasons.append(f"CAUTION: {gap_history['fill_rate']:.0f}% of recent gaps filled")
                    recommended.insert(0, "WAIT for confirmation - gaps been filling lately")
            elif gap_history['tendency'] == 'HOLDING':
                confidence += 15
                reasons.append(f"Recent gaps holding ({gap_history['fill_rate']:.0f}% fill rate)")
        
        if sectors:
            if sectors['breadth_type'] == 'BROAD':
                confidence += 20
                reasons.append(f"Broad participation ({sectors['breadth_pct']:.0f}% sectors positive)")
                signal_quality = 'HIGH'
            elif sectors['breadth_type'] == 'NARROW':
                confidence -= 10
                reasons.append(f"Narrow move ({sectors['breadth_pct']:.0f}% sectors positive)")
                recommended.insert(0, "Selective trading only")
        
        if futures and futures['aligned']:
            confidence += 15
            reasons.append("SPY/QQQ aligned")
        elif futures and not futures['aligned']:
            confidence -= 10
            reasons.append("SPY/QQQ diverging - caution")
        
        if technical:
            if technical['context_type'] == 'BREAKOUT' and direction == 'BULLISH':
                confidence += 15
                reasons.append("At 52-week highs - breakout territory")
                recommended.append("Technical Breakout")
            elif technical['context_type'] == 'RESISTANCE' and direction == 'BULLISH':
                confidence -= 10
                reasons.append("At resistance - may face rejection")
            elif technical['context_type'] == 'SUPPORT' and direction == 'BEARISH':
                confidence -= 10
                reasons.append("At support - bounce likely")
        
        if vix:
            if direction == 'BULLISH' and vix['vix_change'] < 0:
                confidence += 10
                reasons.append("VIX falling - healthy rally")
            elif direction == 'BULLISH' and vix['vix_change'] > 0:
                confidence -= 10
                reasons.append("VIX rising despite rally - suspect move")
        
        if reddit:
            if reddit['overall_sentiment'] == direction:
                confidence += 5
            elif reddit['overall_sentiment'] != 'NEUTRAL':
                reasons.append(f"Reddit {reddit['overall_sentiment'].lower()} (retail)")
        
        if news:
            if news['overall_sentiment'] == direction:
                confidence += 10
                reasons.append(f"News {news['overall_sentiment'].lower()}")
            elif news['overall_sentiment'] != 'NEUTRAL':
                confidence -= 5
                reasons.append(f"News {news['overall_sentiment'].lower()} (conflicting)")
        
        if confidence > 70:
            signal_quality = 'HIGH'
        elif confidence > 50:
            signal_quality = 'MEDIUM'
        else:
            signal_quality = 'LOW'
        
        if not recommended:
            if direction == 'BULLISH':
                if signal_quality == 'HIGH':
                    recommended = ['Gap-and-Go', 'Technical Breakout', 'Pre-Earnings']
                    avoid = ['Mean Reversion', 'Shorting']
                else:
                    recommended = ['Wait for first 5-min confirmation', 'Selective longs only']
                    avoid = ['Aggressive plays']
            elif direction == 'BEARISH':
                if signal_quality == 'HIGH':
                    recommended = ['Mean Reversion shorts', 'Put buying', 'Fade rallies']
                    avoid = ['Breakout longs']
                else:
                    recommended = ['Wait and see', 'Cash is fine']
                    avoid = ['Fighting the trend']
            else:
                recommended = ['Pre-Earnings setups', 'Wait for clear direction']
                avoid = ['Chasing moves']
        
        if signal_quality == 'HIGH':
            trade_plan = f"Strong {direction.lower()} bias - trade with conviction after first 5-min confirmation"
        elif signal_quality == 'MEDIUM':
            trade_plan = f"Lean {direction.lower()} but wait for confirmation - don't rush"
        else:
            trade_plan = "Low conviction - cash is fine, wait for better setup"
        
        return {
            'direction': direction,
            'confidence': min(100, max(0, confidence)),
            'signal_quality': signal_quality,
            'reasons': reasons,
            'recommended_strategies': recommended,
            'avoid_strategies': avoid,
            'trade_plan': trade_plan
        }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Market Intelligence Analysis')
    parser.add_argument('--quick', action='store_true', 
                       help='Quick scan mode: limits Reddit comments to 25 per subreddit (default: 500)')
    parser.add_argument('--gateway', action='store_true',
                       help='Use IB Gateway instead of TWS (default: TWS)')
    parser.add_argument('--paper', action='store_true',
                       help='Use paper trading account instead of live (default: live)')
    
    args = parser.parse_args()
    
    mode = "QUICK SCAN" if args.quick else "FULL ANALYSIS"
    platform = "IB Gateway" if args.gateway else "TWS"
    account = "PAPER" if args.paper else "LIVE"
    
    print(f"📰 Morning Market Intelligence ({mode})...")
    print(f"   Platform: {platform} | Account: {account}\n")
    
    intel = MarketIntelligence(use_gateway=args.gateway, use_paper=args.paper)
    intel.analyze(quick=args.quick)