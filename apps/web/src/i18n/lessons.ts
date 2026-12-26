import type { Locale } from '.'

export interface LessonText {
  title: string
  summary: string
  body: string[]
  example: string
  quiz: { question: string; options: string[]; answer: number; why: string }
}

const en: Record<string, LessonText> = {
  'decision-vs-outcome': {
    title: 'A good decision can lose', summary: 'Why the result of one trade says little about the choice behind it.',
    body: ['A trade result mixes two things: what you decided with what you knew, and what the market did next. You control only the first.', 'Judging by results alone rewards lucky mistakes and punishes sound plans. Over time you learn the wrong lesson.', 'So review in two steps. First read the plan and rate it while the outcome is hidden. Only then look at what happened.'],
    example: 'You risk 1% on a plan that wins 45% of the time and pays twice the risk. It loses. The next nine trades of the same kind still have a positive average, so the loss alone is no reason to change.',
    quiz: { question: 'A trade without a stop made money. What does that show?', options: ['The decision was good', 'The outcome was good, the decision is still weak', 'Stops are not needed'], answer: 1, why: 'The profit does not repair the missing exit. The same habit has no limit when it goes wrong.' },
  },
  'position-sizing': {
    title: 'Size from the stop, not from conviction', summary: 'How to work out a quantity from the loss you accept.',
    body: ['Decide first how much of your equity you can lose on one idea. Then find the distance between entry and stop, costs included. The quantity is the first divided by the second.', 'A wider stop means a smaller position, not a bigger loss. This keeps every trade comparable, whatever the instrument.', 'Always round the quantity down to the allowed step. Rounding up breaks the limit you just set.'],
    example: 'Equity 10,000, risk 1% = 100. Entry 50, stop 48: 2 per unit. 100 ÷ 2 = 50 units. With 0.10 of costs per unit the answer is 47 units, not 50.',
    quiz: { question: 'You move the stop twice as far away and keep the same risk. The quantity should be', options: ['Twice as large', 'The same', 'About half'], answer: 2, why: 'Twice the loss per unit means half the units for the same total risk.' },
  },
  'reward-risk-expectancy': {
    title: 'Win rate means nothing alone', summary: 'How win rate and payoff combine into an average result.',
    body: ['The average result per trade is: win rate × average win − loss rate × average loss. Neither part is enough alone.', 'A system can win 80% of the time and still lose money if the rare losses are large. Another can win 35% of the time and do well.', 'For every plan there is a break-even win rate: 1 ÷ (1 + reward to risk). Costs raise it.'],
    example: 'With a reward to risk of 2, you break even at 1 ÷ 3 = 33%. At a win rate of 45% the average is 0.45 × 2 − 0.55 × 1 = +0.35 R per trade.',
    quiz: { question: 'Reward to risk is 1 after costs. What win rate do you need just to break even?', options: ['33%', '50%', '66%'], answer: 1, why: '1 ÷ (1 + 1) = 50%.' },
  },
  'drawdown-and-ruin': {
    title: 'Losses are not symmetric', summary: 'Why large drawdowns are so hard to recover from.',
    body: ['After a 10% loss you need 11% to recover. After 50% you need 100%. The deeper the hole, the steeper the way out.', 'Losing streaks are normal. At a 50% win rate, a run of seven losses is likely to appear somewhere in 200 trades.', 'Risk per trade decides whether such a run is a nuisance or the end. Test your own numbers in the risk-of-ruin tab.'],
    example: 'Seven losses in a row at 1% risk cost about 7%. At 10% risk they cost about 52%, and you then need more than 100% to come back.',
    quiz: { question: 'An account falls by 25%. How much must it gain to recover?', options: ['25%', '33%', '50%'], answer: 1, why: '1 ÷ 0.75 = 1.333, so 33%.' },
  },
  'correlation-and-concentration': {
    title: 'Five positions can be one bet', summary: 'Why counting positions does not measure diversification.',
    body: ['Positions that move together share the same risk. Five crypto longs often behave like one large one.', 'Correlation describes how returns moved together in the past. It changes, and it tends to rise exactly when markets fall.', 'Look at exposure by asset class and currency as well as by instrument, and at the number of effective positions.'],
    example: 'You risk 1% on each of four coins with a correlation of 0.9. In a sharp fall all four stops can be hit in the same hour, so you really risked close to 4%.',
    quiz: { question: 'Two holdings have a correlation close to 1. Holding both', options: ['Halves the risk', 'Adds little diversification', 'Removes the risk'], answer: 1, why: 'They rise and fall together, so one does not soften the other.' },
  },
  'costs-and-slippage': {
    title: 'Costs are part of the plan', summary: 'How fees and slippage eat close targets.',
    body: ['You pay on the way in and on the way out, on the full position value and not on the amount at risk.', 'Slippage is the difference between the price you wanted and the one you got. It grows in fast markets and on stop orders.', 'The closer the target, the larger the share that costs take. A plan can look good before costs and lose after them.'],
    example: 'Target 0.6% away, stop 0.3% away: reward to risk 2. With 0.1% per side, you gain 0.4% or lose 0.5%. The real ratio is 0.8.',
    quiz: { question: 'Which plan suffers most from the same fee?', options: ['Target 10% away', 'Target 2% away', 'Target 0.5% away'], answer: 2, why: 'The fee is fixed, so it takes the largest share of the smallest target.' },
  },
  'following-rules': {
    title: 'Rules are for bad days', summary: 'How to use broken rules as information.',
    body: ['A rule is a decision you made calmly, for a moment when you will not be calm. Its value shows when you least want to follow it.', 'Record honestly when you break one. Compare the results of trades that followed your rules with those that did not.', 'If a rule is broken all the time, either it does not fit how you trade or you need a smaller size. Change it on purpose, between trades, never during one.'],
    example: 'Rule: at most three trades a day. After two losses you take a fourth and a fifth. Mark both as not compliant. After thirty trades the comparison will tell you what that habit costs.',
    quiz: { question: 'When is the right time to change a rule?', options: ['When it blocks a trade you want', 'Between trades, with a written reason', 'After one loss'], answer: 1, why: 'In the moment you are judging the trade, not the rule.' },
  },
  'holding-discipline': {
    title: 'Letting losers run', summary: 'Why losing trades tend to stay open longer.',
    body: ['Closing a loss makes it real, so people wait. Closing a gain feels safe, so people hurry. This is known as the disposition effect.', 'The result is many small wins and a few large losses, which can sink a good win rate.', 'Write the exit before you enter, both the price and the time. When either is reached, the decision was already made.'],
    example: 'Your winners last 3 hours on average and your losers 19. If the idea was meant for one afternoon, the losers stopped being the same trade long ago.',
    quiz: { question: 'The planned holding time is over, but the stop was not hit. The best first question is', options: ['Would I open this position now?', 'How much do I need to break even?', 'Can I widen the stop?'], answer: 0, why: 'It judges the position on what you know today, not on what you paid.' },
  },
  'sample-size': {
    title: 'How many trades are enough', summary: 'Why early statistics mislead.',
    body: ['With few trades, luck dominates. Ten trades with seven wins are quite possible with no skill at all.', 'A confidence range shows how uncertain a number is. For seven wins in ten it runs from about 40% to 89%.', 'The range narrows slowly: four times as many trades only halves it. Below 30 trades Wanger hides some ratios for this reason.'],
    example: '20 trades with a 60% win rate: the range is about 39% to 78%. 200 trades with the same rate: about 53% to 67%. Only the second is clearly above one half.',
    quiz: { question: 'You have 8 trades and an 88% win rate. What do you know?', options: ['The method works', 'Very little yet', 'You should raise the size'], answer: 1, why: 'Eight trades fit both a great method and plain luck.' },
  },
  overfitting: {
    title: 'The backtest that is too good', summary: 'How trying many settings finds patterns that are not there.',
    body: ['Try enough settings and one will look excellent on past data by chance. The more you try, the better the best one looks.', 'Protect yourself by keeping data the search never saw, checking neighbouring settings, and choosing parameters on one period and testing on the next.', 'A real effect usually survives small changes. A lucky one disappears.'],
    example: 'A 20-bar average gives a Sharpe ratio of 2.1, while 18 and 22 give 0.2. That peak is more likely noise than a discovery.',
    quiz: { question: 'You tested 200 settings and kept the best. Its past result is', options: ['A fair estimate of the future', 'Probably too optimistic', 'Probably too pessimistic'], answer: 1, why: 'Picking the best of many also picks the luckiest.' },
  },
}

const fa: Record<string, LessonText> = {
  'decision-vs-outcome': {
    title: 'تصمیم خوب هم ممکن است ببازد', summary: 'چرا نتیجهٔ یک معامله چیز زیادی دربارهٔ تصمیم پشت آن نمی‌گوید.',
    body: ['نتیجهٔ معامله دو چیز را با هم دارد: تصمیمی که با دانسته‌هایتان گرفتید و کاری که بازار بعدش کرد. فقط اولی دست شماست.', 'قضاوت فقط از روی نتیجه، به اشتباه‌های خوش‌شانس پاداش می‌دهد و برنامه‌های سنجیده را تنبیه می‌کند. کم‌کم درس اشتباه یاد می‌گیرید.', 'پس مرور را دو مرحله‌ای کنید. اول برنامه را در حالی که نتیجه پنهان است بخوانید و امتیاز بدهید. بعد ببینید چه شد.'],
    example: 'روی برنامه‌ای ۱٪ ریسک می‌کنید که ۴۵٪ مواقع برنده است و دو برابر ریسک سود می‌دهد. این بار می‌بازد. نُه معاملهٔ بعدی از همین نوع هنوز میانگین مثبت دارند، پس همین یک ضرر دلیل تغییر نیست.',
    quiz: { question: 'معامله‌ای بدون حد ضرر سود داد. این چه چیزی را نشان می‌دهد؟', options: ['تصمیم خوب بود', 'نتیجه خوب بود، ولی تصمیم هنوز ضعیف است', 'حد ضرر لازم نیست'], answer: 1, why: 'سود، نبودِ راه خروج را جبران نمی‌کند. همین عادت وقتی بد پیش برود سقفی ندارد.' },
  },
  'position-sizing': {
    title: 'حجم را از حد ضرر بگیرید، نه از اطمینان', summary: 'چطور از ضرر قابل قبول به مقدار برسیم.',
    body: ['اول تعیین کنید روی یک ایده چقدر از سرمایه را می‌توانید از دست بدهید. بعد فاصلهٔ ورود تا حد ضرر را با هزینه‌ها حساب کنید. مقدار، اولی تقسیم بر دومی است.', 'حد ضرر دورتر یعنی موقعیت کوچک‌تر، نه ضرر بزرگ‌تر. این‌طور همهٔ معاملات با هر نمادی قابل مقایسه می‌مانند.', 'مقدار را همیشه رو به پایین گرد کنید. گرد کردن رو به بالا همان حدی را می‌شکند که تازه گذاشته‌اید.'],
    example: 'سرمایه ۱۰٬۰۰۰، ریسک ۱٪ یعنی ۱۰۰. ورود ۵۰ و حد ضرر ۴۸: هر واحد ۲. پس ۱۰۰ ÷ ۲ = ۵۰ واحد. با ۰٫۱۰ هزینه برای هر واحد، پاسخ ۴۷ واحد است نه ۵۰.',
    quiz: { question: 'حد ضرر را دو برابر دورتر می‌برید و ریسک را ثابت نگه می‌دارید. مقدار باید', options: ['دو برابر شود', 'همان بماند', 'حدود نصف شود'], answer: 2, why: 'ضرر هر واحد دو برابر شده، پس برای همان ریسک نصف واحد لازم است.' },
  },
  'reward-risk-expectancy': {
    title: 'نرخ برد به‌تنهایی معنا ندارد', summary: 'نرخ برد و نسبت بازده چطور میانگین نتیجه را می‌سازند.',
    body: ['میانگین هر معامله برابر است با: نرخ برد × میانگین سود − نرخ باخت × میانگین ضرر. هیچ‌کدام تنها کافی نیست.', 'روشی می‌تواند ۸۰٪ مواقع ببرد و باز ضرر بدهد، اگر ضررهای کمیابش بزرگ باشند. روشی دیگر با ۳۵٪ برد می‌تواند خوب باشد.', 'هر برنامه یک نرخ برد سربه‌سر دارد: ۱ ÷ (۱ + بازده به ریسک). هزینه‌ها آن را بالا می‌برند.'],
    example: 'با بازده به ریسک ۲، نقطهٔ سربه‌سر ۱ ÷ ۳ یعنی ۳۳٪ است. با نرخ برد ۴۵٪ میانگین برابر ۰٫۴۵ × ۲ − ۰٫۵۵ × ۱ = ۰٫۳۵+ R در هر معامله است.',
    quiz: { question: 'بازده به ریسک پس از هزینه‌ها ۱ است. برای سربه‌سر شدن چه نرخ بردی لازم است؟', options: ['۳۳٪', '۵۰٪', '۶۶٪'], answer: 1, why: '۱ ÷ (۱ + ۱) = ۵۰٪.' },
  },
  'drawdown-and-ruin': {
    title: 'ضرر و جبران متقارن نیستند', summary: 'چرا جبران افت‌های بزرگ این‌قدر سخت است.',
    body: ['پس از ۱۰٪ ضرر، ۱۱٪ سود لازم است. پس از ۵۰٪ ضرر، ۱۰۰٪. هرچه چاله عمیق‌تر، راه بیرون آمدن تندتر.', 'ضررهای پشت‌سرهم عادی‌اند. با نرخ برد ۵۰٪، در ۲۰۰ معامله به احتمال زیاد جایی هفت ضرر پیاپی دیده می‌شود.', 'ریسک هر معامله تعیین می‌کند که این اتفاق فقط آزاردهنده باشد یا پایان کار. عددهای خودتان را در بخش ریسک نابودی بیازمایید.'],
    example: 'هفت ضرر پیاپی با ریسک ۱٪ حدود ۷٪ هزینه دارد. با ریسک ۱۰٪ حدود ۵۲٪، و بعد بیش از ۱۰۰٪ سود برای جبران لازم است.',
    quiz: { question: 'حسابی ۲۵٪ افت می‌کند. چقدر باید سود کند تا برگردد؟', options: ['۲۵٪', '۳۳٪', '۵۰٪'], answer: 1, why: '۱ ÷ ۰٫۷۵ = ۱٫۳۳۳، یعنی ۳۳٪.' },
  },
  'correlation-and-concentration': {
    title: 'پنج موقعیت می‌تواند یک شرط باشد', summary: 'چرا شمردن موقعیت‌ها تنوع را نمی‌سنجد.',
    body: ['موقعیت‌هایی که با هم حرکت می‌کنند ریسک مشترک دارند. پنج خرید رمزارز اغلب مثل یک خرید بزرگ رفتار می‌کند.', 'همبستگی می‌گوید بازده‌ها در گذشته چطور با هم حرکت کرده‌اند. تغییر می‌کند و معمولاً درست وقتی بازار می‌ریزد بالا می‌رود.', 'علاوه بر نماد، مواجهه را به تفکیک نوع دارایی و ارز و تعداد موقعیت‌های مؤثر هم ببینید.'],
    example: 'روی هر یک از چهار رمزارز با همبستگی ۰٫۹ به اندازهٔ ۱٪ ریسک می‌کنید. در یک ریزش تند هر چهار حد ضرر ممکن است در یک ساعت بخورند، پس در عمل نزدیک ۴٪ ریسک کرده‌اید.',
    quiz: { question: 'همبستگی دو دارایی نزدیک ۱ است. داشتن هر دو', options: ['ریسک را نصف می‌کند', 'تنوع چندانی نمی‌دهد', 'ریسک را از بین می‌برد'], answer: 1, why: 'با هم بالا و پایین می‌روند و هیچ‌کدام دیگری را نرم نمی‌کند.' },
  },
  'costs-and-slippage': {
    title: 'هزینه بخشی از برنامه است', summary: 'کارمزد و لغزش چطور هدف‌های نزدیک را می‌خورند.',
    body: ['هم هنگام ورود می‌پردازید و هم هنگام خروج، آن هم روی کل ارزش موقعیت و نه مبلغ ریسک.', 'لغزش، فاصلهٔ قیمتی است که می‌خواستید با قیمتی که گرفتید. در بازار تند و سفارش توقف بیشتر می‌شود.', 'هرچه هدف نزدیک‌تر باشد سهم هزینه بیشتر است. برنامه‌ای ممکن است پیش از هزینه خوب و پس از آن زیان‌ده باشد.'],
    example: 'هدف ۰٫۶٪ و حد ضرر ۰٫۳٪ دورتر: نسبت ۲. با ۰٫۱٪ هزینه در هر طرف، ۰٫۴٪ سود یا ۰٫۵٪ ضرر می‌کنید. نسبت واقعی ۰٫۸ است.',
    quiz: { question: 'کدام برنامه از یک کارمزد یکسان بیشتر آسیب می‌بیند؟', options: ['هدف با فاصلهٔ ۱۰٪', 'هدف با فاصلهٔ ۲٪', 'هدف با فاصلهٔ ۰٫۵٪'], answer: 2, why: 'کارمزد ثابت است و از کوچک‌ترین هدف بیشترین سهم را می‌برد.' },
  },
  'following-rules': {
    title: 'قانون برای روز بد است', summary: 'چطور از قانون‌های نقض‌شده اطلاعات بگیریم.',
    body: ['قانون تصمیمی است که در آرامش گرفته‌اید، برای لحظه‌ای که آرام نیستید. ارزشش وقتی معلوم می‌شود که کمتر از همیشه می‌خواهید رعایتش کنید.', 'وقتی قانونی را می‌شکنید صادقانه ثبت کنید. نتیجهٔ معاملات پایبند به قانون را با بقیه مقایسه کنید.', 'اگر قانونی مدام نقض می‌شود، یا با شیوهٔ شما جور نیست یا باید حجم را کم کنید. آن را آگاهانه و میان معاملات تغییر دهید، نه وسط یکی.'],
    example: 'قانون: روزی حداکثر سه معامله. پس از دو ضرر، چهارمی و پنجمی را هم می‌گیرید. هر دو را «رعایت‌نشده» علامت بزنید. پس از سی معامله، مقایسه نشان می‌دهد این عادت چقدر هزینه دارد.',
    quiz: { question: 'چه زمانی برای تغییر قانون درست است؟', options: ['وقتی جلوی معاملهٔ دلخواه را می‌گیرد', 'میان معاملات و با دلیل نوشته‌شده', 'بعد از یک ضرر'], answer: 1, why: 'در آن لحظه دارید معامله را قضاوت می‌کنید، نه قانون را.' },
  },
  'holding-discipline': {
    title: 'نگه داشتن ضررها', summary: 'چرا معاملات ضررده معمولاً بیشتر باز می‌مانند.',
    body: ['بستن ضرر آن را واقعی می‌کند، پس آدم‌ها صبر می‌کنند. بستن سود حس امنیت می‌دهد، پس عجله می‌کنند. به این «اثر تمایلی» می‌گویند.', 'نتیجه‌اش سودهای کوچک زیاد و چند ضرر بزرگ است که نرخ برد خوب را هم خراب می‌کند.', 'خروج را پیش از ورود بنویسید، هم قیمت و هم زمان. وقتی یکی رسید، تصمیم از قبل گرفته شده است.'],
    example: 'سودها به‌طور میانگین ۳ ساعت و ضررها ۱۹ ساعت باز می‌مانند. اگر ایده برای یک بعدازظهر بود، آن ضررها مدت‌هاست معاملهٔ دیگری شده‌اند.',
    quiz: { question: 'مدت برنامه‌ریزی‌شده تمام شده ولی حد ضرر نخورده است. اولین پرسش خوب کدام است؟', options: ['آیا الان این موقعیت را باز می‌کردم؟', 'چقدر مانده تا سربه‌سر شوم؟', 'می‌شود حد ضرر را دورتر ببرم؟'], answer: 0, why: 'موقعیت را با دانسته‌های امروز می‌سنجد، نه با قیمتی که پرداخته‌اید.' },
  },
  'sample-size': {
    title: 'چند معامله کافی است', summary: 'چرا آمار اولیه گمراه می‌کند.',
    body: ['با معاملات کم، شانس حاکم است. هفت برد در ده معامله بدون هیچ مهارتی هم کاملاً ممکن است.', 'بازهٔ اطمینان نشان می‌دهد یک عدد چقدر نامطمئن است. برای هفت برد در ده، حدود ۴۰٪ تا ۸۹٪ است.', 'بازه آهسته تنگ می‌شود: چهار برابر معامله فقط نصفش می‌کند. به همین دلیل ونگر زیر ۳۰ معامله برخی نسبت‌ها را پنهان می‌کند.'],
    example: '۲۰ معامله با نرخ برد ۶۰٪: بازه حدود ۳۹٪ تا ۷۸٪ است. ۲۰۰ معامله با همان نرخ: حدود ۵۳٪ تا ۶۷٪. فقط دومی آشکارا بالای نصف است.',
    quiz: { question: '۸ معامله با نرخ برد ۸۸٪ دارید. چه می‌دانید؟', options: ['روش جواب می‌دهد', 'هنوز خیلی کم', 'باید حجم را زیاد کنید'], answer: 1, why: 'هشت معامله هم با روش عالی جور است و هم با شانس خالص.' },
  },
  overfitting: {
    title: 'بک‌تستی که زیادی خوب است', summary: 'چطور آزمودن حالت‌های زیاد، الگویی می‌یابد که وجود ندارد.',
    body: ['به‌اندازهٔ کافی تنظیم امتحان کنید، یکی تصادفاً روی گذشته عالی به نظر می‌رسد. هرچه بیشتر امتحان کنید، بهترینشان بهتر دیده می‌شود.', 'برای محافظت، داده‌ای را نگه دارید که جست‌وجو ندیده، تنظیم‌های همسایه را ببینید و پارامتر را در یک دوره انتخاب و در دورهٔ بعد بیازمایید.', 'اثر واقعی معمولاً با تغییر کوچک باقی می‌ماند. اثر شانسی ناپدید می‌شود.'],
    example: 'میانگین ۲۰ کندلی نسبت شارپ ۲٫۱ می‌دهد، ولی ۱۸ و ۲۲ فقط ۰٫۲. آن قله بیشتر به نویز می‌ماند تا کشف.',
    quiz: { question: '۲۰۰ تنظیم را آزموده و بهترین را نگه داشته‌اید. نتیجهٔ گذشته‌اش', options: ['برآورد منصفانه‌ای از آینده است', 'احتمالاً زیادی خوش‌بینانه است', 'احتمالاً زیادی بدبینانه است'], answer: 1, why: 'انتخاب بهترین از میان زیاد، خوش‌شانس‌ترین را هم انتخاب می‌کند.' },
  },
}

export const LESSONS: Record<Locale, Record<string, LessonText>> = { en, fa }
