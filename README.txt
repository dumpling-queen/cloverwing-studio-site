Cloverwing Studio — new website (v2) source backup
Taken 30 November 2026, at the end of Stage 6 (photography).

WHAT'S IN HERE
  build.py                the generator. Run: python3 build.py --preview
  content/site.json       site name, navigation, all page copy, contact settings
  content/products.json   the product catalogue
  content/legal/*.md      the three legal pages, in plain text you can edit
  assets/css/site.css     brand stylesheet (self-hosted @font-face at the top)
  assets/fonts/           web fonts + their SIL Open Font Licence files
  assets/img/             logo, favicon, book covers, sharing image, samples
  originals/              YOUR UNTOUCHED HIGH-RESOLUTION FILES
  dist/                   the finished website, exactly as published

TO REBUILD
  Needs Python 3 only. No packages, no npm, no build tools.
      python3 build.py --preview   preview banner, sample product, review notes
      python3 build.py             the real site: none of those three
  Everything is written into dist/.

=============================================================
TURNING THE CONTACT FORM ON — about five minutes, no payment
=============================================================
The form is built and working, but it is not connected to anything yet, so it
honestly tells visitors to email you instead. It will never pretend a message
was sent.

To connect it:

  1. Go to web3forms.com
  2. Type cloverwing_studio@outlook.com into the box on their home page and
     press the button. There is no account to create and no card to enter.
  3. They email you an "access key" — a long line of letters and numbers.
     Open that email and copy the key.
  4. Send me the key and I will put it in place, or if you would rather do it
     yourself: open content/site.json, find the line
           "web3forms_key": null,
     and replace null with your key inside quote marks, like this:
           "web3forms_key": "a1b2c3d4-0000-0000-0000-abcdefabcdef",
     then rebuild.

  That is the whole job. The form then emails every enquiry straight to your
  Outlook inbox.

  What it costs: nothing. Their free plan covers 250 messages a month, which is
  far more than a new site receives, and there is no card on file to be charged
  if you ever went over — they would simply stop until the next month.

  Spam protection is already built in: an invisible "honeypot" field that real
  people never see but automated spam bots fill in, which makes the message get
  thrown away. Web3Forms also runs its own spam checking.

=============================================================
THE LEGAL PAGES
=============================================================
Three drafts are written and live on the preview: Privacy Policy, Terms of Use
and Affiliate Disclosure. They are written for an Australian creative business
that sends customers to outside retailers.

They are drafts, not legal advice, and nothing in them claims that the site
complies with any law. Six items need a decision from you — they appear as
yellow "Needs your confirmation" boxes on the preview pages.

Those yellow boxes only appear on the preview. They are automatically stripped
out of the real site, so your visitors will never see your internal notes. The
build also prints a warning if you try to make a real site while any are open.

IMPORTANT
  All links are RELATIVE, never starting with "/". Add links via the link()
  helper in build.py rather than writing paths by hand.

  This is the NEW site. It is entirely separate from the existing live site at
  www.cloverwingstudio.net, which is untouched.

=============================================================
ADDING A PRODUCT
=============================================================
One record in content/products.json is all it takes. Copy an existing record,
change the fields, and the build creates the product page, lists it in its
collection, adds it to the site search and to sitemap.xml.

Leave "buy_url" as null until a purchase link is confirmed. With no link the
page shows "A purchase link for this title is being confirmed" instead of a
button, so nothing invented is ever published. Set "collection" to one of
books-learning, art, photography or cute-finds.

=============================================================
REPLACING A PHOTOGRAPH
=============================================================
Every picture is named in claude/image-replacement-list.md. To change one,
send it to me and say which it replaces. Behind the scenes each is one line in
content/site.json, so nothing else has to change.

The visible collection pictures each appear TWICE — as a square tile on the
homepage and inside a circle on the About page — from a single file. Change
one, both update.

Every photograph has a half-size twin ending in "-sm" (art.webp has
art-sm.webp) that phones load instead of the big one. If you drop a new
picture over the old one and the "-sm" twin is not remade, the build spots
that the twin is now out of date and simply serves your new picture at every
screen size, and prints a line like:

    ! art-sm.webp is OLDER than img/collections/art.webp — phones would
      show the previous picture; delete art-sm.webp or regenerate it

So a replacement is never silently half-applied: the worst case is that
phones download a slightly larger file until the small twin is remade.
Send me the new picture and I will remake the twin.

THE BOOKSHELF IS THE ONE EXCEPTION. The two book covers are placed on top of
the shelf photograph at measured positions, so a new shelf photo also needs
its plank positions measured. They live in content/site.json as:
    "shelf_tops": [39.2, 72.6]     percentage down the image of each plank's
                                   top surface, where the covers rest
    "shelf_ratio": "2000 / 1229"   the photograph's width / height
Send a new shelf photo and I will measure these for you. Leave the middle of
the shelves bare so the covers have somewhere to sit.

=============================================================
PURCHASE LINKS — MORE THAN ONE SHOP PER BOOK
=============================================================
Each product can carry a list of retailers. One entry = one button, in order:

    "retailers": [
      { "id": "amazon-au",
        "label": "Buy on Amazon Australia",
        "url": "https://www.amazon.com.au/dp/1923943014",
        "region": "AU", "retailer": "Amazon Australia",
        "is_affiliate": false, "status": "published", "order": 1 },
      ...
    ]

Label and URL are edited independently, so adding a third shop, another
country, or an affiliate version later is a data edit — the page template
never changes. Set "status" to anything other than "published" to hide a
button without deleting it.

"is_affiliate": true adds rel="sponsored" to that one button. These Amazon
links are ordinary retail links, NOT affiliate links, so they are false and
carry no tracking code.

Prices stay optional. With retailers listed, the page prints "Prices and
delivery times are set by each retailer" instead of a figure, so nothing on
the site can go stale.

A product with no "retailers" list falls back to the older single "buy_url"
and "button_label" pair, so nothing already in the catalogue breaks.

=============================================================
REPLACING THE SAGE WATERCOLOUR BACKGROUNDS
=============================================================
The soft sage washes behind the homepage band, the About closing panel, the
About page title and the footer are drawn by the site itself. When your own
hand-painted, scanned watercolours are ready, they drop straight in.

Put a file in  assets/img/washes/  named after the wash you want to replace:

    ribbon.png     the pale band across the homepage
    closing.png    the panel at the foot of the About page
    footer.png     the wash behind the footer
    title.png      the brushstroke behind a page title

.webp, .png, .jpg and .jpeg all work; .webp is smallest. A file with
transparency around the edges of the painted shape works best, because the
ivory page shows through it.

That is the whole job. The build notices the file and uses your painting
instead of the drawn wash, and switches off the filter that was making the
drawn version look hand-painted — your own edges are the real thing and
should not be smeared. Delete the file and the drawn wash comes back.

Nothing is required: a wash with no file supplied keeps the current look, so
you can replace them one at a time rather than all at once.

Rough sizes to aim for: ribbon and closing about 1600x600, footer about
1800x700, title about 700x200. They are stretched to fit, so a little larger
is safer than a little smaller.

TEMPORARILY HIDDEN ART COLLECTION
The Art collection source, catalogue entries, artwork, and CMS fields are retained.
To restore the standalone Art collection, remove "art" from hidden_collections
in content/site.json, then build and review on Draft. The photography collection
continues at /photography/ with its existing photos and Art & Photography label.
