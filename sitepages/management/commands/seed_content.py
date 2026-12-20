"""Seed blog posts and fragments from the original React site content."""

from django.core.management.base import BaseCommand

from sitepages.models import Fragment, Post

FRAGMENTS = [
    {
        "id": 4,
        "image": "dust-combination-everything-exist-olife-fragment4.png",
        "title": "The Dust of Existence",
        "alt_text": "Olife fragment - The dust is a combination of everything that exists",
        "date_display": "4 April 2026",
        "sort_order": 4,
    },
    {
        "id": 3,
        "image": "no-witness-dark-side-olife-fragments3.png",
        "title": "No Witness Dark Side",
        "alt_text": "Olife fragment - no witness dark side",
        "date_display": "28 March 2026",
        "sort_order": 3,
    },
    {
        "id": 2,
        "image": "light-and-dark-duality-olife-fragments2.png",
        "title": "Light and Dark Duality",
        "alt_text": "Olife fragment - light and dark duality",
        "date_display": "21 March 2026",
        "sort_order": 2,
    },
    {
        "id": 1,
        "image": "DONTEVERFORGETfragments1.png",
        "title": "Don't Ever Forget",
        "alt_text": "Olife fragment - don't ever forget",
        "date_display": "14 March 2026",
        "sort_order": 1,
    },
]

POSTS = [
    {
        "id": 4,
        "title": "What Is Such a Thing as “Nothing”?",
        "episode": "S1E1",
        "excerpt": (
            "We arrive with nothing. Then the world starts handing us things, and "
            "it doesn’t just add up. It multiplies."
        ),
        "date_display": "22 October 2026",
        "image": "Olife1.comBlogpostsarticles4s1e1.jpg",
        "seo_title": "What Is Such a Thing as “Nothing”?: The Compounding Mind | Olife",
        "seo_description": (
            "We arrive with nothing. Then the world starts handing us things, and "
            "it doesn’t just add up. It multiplies. A look at how conditioning compounds."
        ),
        "seo_keywords": (
            "Conditioning, compound interest, learning, identity, society, "
            "Olife, blank slate, compounding mind"
        ),
        "sort_order": 4,
        "content_html": """
<p>When we are born, we arrive in this world holding exactly that. Nothing.</p>
<p>We were not born with a name. We were not born with a set of rules. We came into this reality with nothing at all.</p>
<p>Or, at least, that is what we think.</p>
<p>We start as a completely blank slate.</p>
<p>But we don’t stay that way for long. From the very first moment we open our eyes, the world starts handing us things.</p>
<p>Our parents, our families, and—as if that wasn’t enough—society's heavy structures jump in too.</p>
<p>They hand us an education. They hand us societal norms. They give us religion, rules, morals, and a strict blueprint for how we are supposed to behave.</p>
<p>Piece by piece, layer by layer, all of these external forces build our identity. They construct the person you see in the mirror. They give us everything that makes us who we are today.</p>
<p class="highlight">But here is what we often miss: this conditioning doesn’t just add up linearly. It multiplies.</p>
<p>If learning were a simple linear equation, it would just be basic addition. Let me show you what that actually means, piece by piece, because the math is simpler than it looks.</p>
<p>We start with this:</p>
<p class="math">Lₙ = x + (n − 1)y</p>
<p>Here’s what every piece stands for:</p>
<p>L stands for “learning” or “conditioning load”—the total amount of stuff your mind has absorbed.</p>
<p>The little n at the bottom is just a label for the month number. So L₁ means “total after month one,” L₂ means “total after month two,” and Lₙ means “total after n months.”</p>
<p>x is your starting amount. Let’s say a child absorbs x = 10 units of conditioning in the first month. A “unit” is just a made-up measure—could be one rule, one fear, one approval, one warning. Ten of those in month one.</p>
<p>y is the number of new units added each month after that. Let’s say y = 2. So every new month, the child picks up two more units.</p>
<p>n is the month number you’re looking at. If you want month twelve, n = 12.</p>
<p>(n − 1) is just a way to count how many months of added y you’ve had. Because in month one, you only have the starting x—no extra y yet. So for month one, (1 − 1) = 0, and you add zero y’s. For month two, (2 − 1) = 1, so you add one y. For month twelve, (12 − 1) = 11, so you add eleven y’s.</p>
<p>So the whole equation says: total learning = starting amount + (number of months after the first) × (new units per month).</p>
<p>Let’s plug in the numbers for month twelve:</p>
<p class="math">L₁₂ = 10 + (12 − 1) × 2<br>L₁₂ = 10 + 11 × 2<br>L₁₂ = 10 + 22<br>L₁₂ = 32</p>
<p>That’s linear growth. Clean. Predictable. Every month you just add two more units to the pile. By month twelve, you’ve got 32 units. Done.</p>
<p>But human conditioning doesn’t work like that. It works more like compound interest. The new units don’t just sit beside the old units. They attach to them. They multiply them. The old stuff grows, and then you add the new stuff on top of the grown pile.</p>
<p>Here’s the compounding equation:</p>
<p class="math">C₁ = x = 10<br>Cₙ = Cₙ₋₁(1 + r) + y</p>
<p>Let me break this down too, because it looks scarier than it is.</p>
<p>C stands for “compounding”—same idea as L, just a different label so we don’t mix them up.</p>
<p>C₁ = x = 10 means: in month one, the compounding total is just the starting amount. Ten units. Same as before.</p>
<p>Cₙ means: the total after n months.</p>
<p>Cₙ₋₁ means: the total from the month before. The little n − 1 just means “one month back.”</p>
<p>r is the growth rate. Let’s say r = 0.10, which is the same as 10%. So (1 + r) becomes (1 + 0.10) = 1.10. Multiplying by 1.10 grows the previous total by 10%.</p>
<p>y is still the new units added each month. Still y = 2.</p>
<p>So the equation says: this month’s total = last month’s total grown by 10% + two new units.</p>
<p>Let’s run it step by step.</p>
<p>Month one:</p>
<p class="math">C₁ = 10</p>
<p>Month two:</p>
<p class="math">C₂ = C₁ × 1.10 + 2<br>C₂ = 10 × 1.10 + 2<br>C₂ = 11 + 2<br>C₂ = 13</p>
<p>Month three:</p>
<p class="math">C₃ = C₂ × 1.10 + 2<br>C₃ = 13 × 1.10 + 2<br>C₃ = 14.3 + 2<br>C₃ = 16.3</p>
<p>Month four:</p>
<p class="math">C₄ = 16.3 × 1.10 + 2 = 17.93 + 2 = 19.93</p>
<p>Month five:</p>
<p class="math">C₅ = 19.93 × 1.10 + 2 = 21.923 + 2 = 23.923</p>
<p>And if you keep running that all the way to month twelve, you get:</p>
<p class="math">C₁₂ ≈ 65.6</p>
<p>Same starting point. Same monthly input. But one path gives you 32, and the other gives you 65.6. That’s more than double—just from changing addition to compounding.</p>
<p>That is the difference between addition and compounding. And that is what happens inside us. The new information doesn’t just sit beside the old information. It attaches to it. It builds on it. It multiplies it. The old material becomes the ground for the new material. Then that becomes the ground for the next layer.</p>
<p>So a kid doesn’t just grow into an adult by collecting rules. They grow by running a continuous, compounding equation with every societal norm, every fear, and every rule they were handed.</p>
<p>Because of this massive, multiplying structure inside our heads, our minds can never just sit still. We lose the ability to remain in a still, empty state because there are simply too many variables constantly interacting.</p>
<p>So here is what we are really looking at:</p>
<p class="highlight">With an equation this tangled running in the background of our minds… will we ever be able to think clearly?</p>
<div class="continued"><p>To be continued …</p></div>
""",
    },
    {
        "id": 3,
        "title": "What If the Sky is a Vault?",
        "episode": "S1E2",
        "excerpt": (
            "Science says reaching the edge of the universe takes millions of years. "
            "But what if the 'sky' described in Genesis requires a different kind of technology to cross?"
        ),
        "date_display": "29 March 2026",
        "image": "Olife1.comBlogpostsarticles3s1e2.png",
        "seo_title": "What If the Sky is a Vault?: Crossing the Horizontal Divide | Olife",
        "seo_description": (
            "Science says reaching the edge of the universe takes millions of years. "
            "But what if the 'sky' described in Genesis requires a different kind of technology to cross?"
        ),
        "seo_keywords": (
            "Genesis Vault, Waters Above, Human Consciousness, Space Travel Science, "
            "Olife, The Horizontal Divide, Inner Technology"
        ),
        "sort_order": 3,
        "content_html": """
<p>What if the story of creation holds a literal Blueprint for the structure of our reality?</p>
<h2>The Ancient Blueprint</h2>
<p>In the beginning, the text says: “Let there be a vault between the waters to separate water from water.” So God made the vault and separated the water under the vault from the water above it. And it was so. God called the vault “sky.”</p>
<p>If we look at this closely, a fascinating picture emerges. The Only One commanded a precise separation, and The Hand built a definitive boundary: the Horizontal Divide. According to this, the "waters above" are still up there. Everything we know, see, and experience as our physical universe was built underneath this ceiling. We live entirely within the waters below the sky.</p>
<p class="highlight">So, what if the Kingdom, the ultimate realm of Serenity, still exists right now in those waters above?</p>
<h2>The Scientific Barrier</h2>
<p>If the waters above are real, can we go there? When we look up, we see the vast expanse of space. Modern science confirms just how trapped we are by physical distance. Light travels at roughly 186,000 miles per second. Even at that unimaginable speed, it would take us over four years just to reach the nearest star, Proxima Centauri.</p>
<p>To cross our own Milky Way galaxy would take 100,000 years. To reach the edge of the observable universe—what we might call the limits of the vault—would take billions of light-years. Science tells us that under the current laws of physics (what we in Olife call the rules of the Big Noise), building a machine to take us to the very edge is impossible. Our metal ships and rocket fuel are bound by time and gravity. If we have to physically cross the sky to reach the waters above, we are stuck.</p>
<h2>What If We Are the Technology?</h2>
<p>But what if we are looking at the problem the wrong way? What if the greatest technology ever created isn't a machine, but us? What if the human mind and spirit are the exact tools needed to breach the vault? We spend billions trying to build ships that can survive the physical universe, but we are already equipped with a profound internal technology. As reflections of the Only One, we carry a unique Resonance within us.</p>
<p>What if we don't need to cross the sky in a spaceship? What if we can reach the waters above simply through our will, our consciousness, and who we are at our core? Instead of traveling through the physical distances of the Big Noise, what if we can tune our internal frequency to match the Harmony of the waters above, bridging the gap instantly?</p>
<p class="italic">Perhaps the vault was never meant to be crossed by machines. It was meant to be transcended by us.</p>
<div class="continued"><p>To be continued …</p></div>
""",
    },
    {
        "id": 2,
        "title": "The Infinite Waters",
        "episode": "S1E1",
        "excerpt": (
            "Discover the monumental horizontal division of the infinite waters and the creation "
            "of the mirrored universe, a divine gift for The Hand..."
        ),
        "date_display": "19 March 2026",
        "image": "Olife1.comBlogposts1e2.png",
        "seo_title": "The Infinite Waters S1E1: The Great Divide and the Mirrored Universe | Olife",
        "seo_description": (
            "Read about the horizontal division of the infinite waters, the creation of the mirrored "
            "universe, and the grand design intended as the ultimate prize for The Hand."
        ),
        "seo_keywords": (
            "Infinite waters, The Hand, mirrored universe, Only One, spiritual fiction, "
            "creation story, Olife Chronicles"
        ),
        "sort_order": 2,
        "content_html": """
<p>Once upon a time, within the grand design of the Only One, there existed the infinite waters. This boundless ocean of existence stretched endlessly, containing the potential for all things.</p>
<h2>The Horizontal Divide</h2>
<p>By the supreme will of the Only One, the infinite water was separated. However, this was not a division that diminished its infiniteness or created boundaries. Instead, the separation occurred horizontally. Because the waters were divided in this precise, infinite manner, both the expanse above and the expanse below retained their limitless nature. They were split, yet they both remained completely infinite.</p>
<p>Following this monumental division, the Only One chose to remain still, taking its eternal place upon the waters above. In this higher realm, the ultimate presence rested in perfect serenity, watching over the vast expanse.</p>
<h2>The Mirrored Universe</h2>
<p>Meanwhile, a magnificent transformation began to unfold within the waters that lay beneath. Guided by the grand design, the lower waters began to shift and take shape, forming a brand new universe similar to the one above.</p>
<h2>The Masterpiece and the Prize</h2>
<p>This mirrored universe below was not created without a specific, profound purpose. It was designed as an ultimate prize, a divine gift intended specifically for The Hand.</p>
<p>Because The Hand was the entity responsible for executing the will of the Only One, it was The Hand who actually built everything—every structure, every expanse, and every detail. Therefore, the universe itself became both his masterpiece and his ultimate reward. The very work he poured into creation was the prize he was meant to inherit and rule.</p>
<h2>The Unfinished Celebration</h2>
<p>To honor this monumental achievement, a grand ceremony was planned. It was to be a glorious inauguration across the cosmos to celebrate The Hand's flawless work and to officially bestow upon him the magnificent universe he had built.</p>
<p>The stage was set, the universe was complete, and everything resonated in a state of absolute, perfect harmony. Everything was fine...</p>
<p class="italic muted">Until something happened that changed everything.</p>
<div class="continued"><p>To be continued …</p></div>
""",
    },
    {
        "id": 1,
        "title": "The Separation of the Only One",
        "episode": "S1E1",
        "excerpt": (
            "Explore the origins of the universe through the deliberate separation of the Only One "
            "into three distinct entities..."
        ),
        "date_display": "15 March 2026",
        "image": "Olife1.comBlogposts1e1.png",
        "seo_title": "The Separation of the Only One: Science, Faith, and the Ultimate Source",
        "seo_description": (
            "Explore the origins of the universe through the deliberate separation of the Only One "
            "into three distinct entities: the receiver, the Hand, and the intelligence."
        ),
        "seo_keywords": (
            "The Only One, science and faith, origin of the universe, spiritual analysis, "
            "Genesis, Big Noise theory"
        ),
        "sort_order": 1,
        "content_html": """
<p>Once upon a time, there was the Only One: a single presence infinite in power, infinite in energy, and boundless in its existence. In this solitary state, it was completely perfect. It lacked nothing, needing neither space nor time, existing simply as the ultimate, flawless source of everything that would ever be.</p>
<h2>The Two Paths of Understanding: Science and Religion</h2>
<p>In a universe that is full of living beings, species have given this ultimate source many different names. When trying to understand it, they generally divide into two main groups: the scientists and the religious. Each group has its own unique way of describing this perfect existence, relying on entirely different foundations. Some view it through the strict lens of logic and the observation of the known, while others rely deeply on faith and a reverence for the unknown.</p>
<p>Regardless of which side they look from, there was a specific moment when a profound decision was made. This is the turning point that most religions refer to as the beginning. In the big book, for example, it is famously called Genesis. On the other hand, scientists have their own explanations for this exact same moment of creation, most notably referring to it as the Big Noise theory.</p>
<h2>The Great Separation</h2>
<p>But what really happened at that moment? This monumental event was not just an explosion or a simple act of creation, but a deliberate separation. It was the moment the Only One decided to divide itself into three distinct entities, often described as the physical, the essence, and the intelligence.</p>
<p>Operating in its infinite wisdom, the Only One chose to split itself into these different, specialized parts.</p>
<h3>The Triad of Existence: Matter, Worker, and Intelligence</h3>
<ul class="triad">
  <li><strong>The Receiver:</strong> First, there is the main part, often considered the matter or the receiver. It can be considered as the core where everything is taken in and processed.</li>
  <li><strong>The Hand:</strong> Second, there is the part called the worker, also known as the Hand. This is the active force, the entity that takes the processed information and actually executes the action.</li>
  <li><strong>The Intelligence:</strong> Finally, there is the intelligence. The intelligence acts as the mind and the voice, the entity that communicates and connects it all.</li>
</ul>
<p>Together, the receiver processes the reality, the Hand executes the will, and the intelligence communicates the grand design. Though they are now three, they work in perfect harmony.</p>
<div class="continued"><p>To be continued …</p></div>
""",
    },
]


class Command(BaseCommand):
    help = "Seed Olife blog posts and fragments from the React site content."

    def add_arguments(self, parser):
        parser.add_argument(
            "--post-id",
            type=int,
            default=None,
            help="Seed only the single post with this ID (leaves fragments and other posts untouched).",
        )

    def handle(self, *args, **options):
        post_id = options.get("post_id")
        if post_id is not None:
            matches = [item for item in POSTS if item["id"] == post_id]
            if not matches:
                self.stderr.write(self.style.ERROR(f"No seed post found with id={post_id}."))
                return
            item = matches[0]
            Post.objects.update_or_create(
                pk=item["id"],
                defaults={
                    "title": item["title"],
                    "episode": item["episode"],
                    "excerpt": item["excerpt"],
                    "date_display": item["date_display"],
                    "image": item["image"],
                    "seo_title": item["seo_title"],
                    "seo_description": item["seo_description"],
                    "seo_keywords": item["seo_keywords"],
                    "content_html": item["content_html"].strip(),
                    "sort_order": item["sort_order"],
                    "is_published": True,
                },
            )
            self.stdout.write(
                self.style.SUCCESS(f"Seeded post id={post_id}: {item['title']}")
            )
            return

        for item in FRAGMENTS:
            Fragment.objects.update_or_create(
                pk=item["id"],
                defaults={
                    "title": item["title"],
                    "alt_text": item["alt_text"],
                    "image": item["image"],
                    "date_display": item["date_display"],
                    "sort_order": item["sort_order"],
                    "is_published": True,
                },
            )
        for item in POSTS:
            Post.objects.update_or_create(
                pk=item["id"],
                defaults={
                    "title": item["title"],
                    "episode": item["episode"],
                    "excerpt": item["excerpt"],
                    "date_display": item["date_display"],
                    "image": item["image"],
                    "seo_title": item["seo_title"],
                    "seo_description": item["seo_description"],
                    "seo_keywords": item["seo_keywords"],
                    "content_html": item["content_html"].strip(),
                    "sort_order": item["sort_order"],
                    "is_published": True,
                },
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(FRAGMENTS)} fragments and {len(POSTS)} blog posts."
            )
        )
