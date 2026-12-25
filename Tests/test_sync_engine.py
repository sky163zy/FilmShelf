"""End-to-end synthetic offline updates. No source articles or photos required."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syncfx import engine, network, parser

index = parser.SECTIONS['V']
post = network.BASE+'2025/08/31/larch-test/'
extra = network.BASE+'2025/09/01/sample-two/'
image = network.BASE+'wp-content/uploads/2025/08/photo.jpg'
other = image.replace('photo.', 'other.')
table = ('Film Simulation: Provia<br>Dynamic Range: DR100<br>White Balance: Daylight, +1 Red &amp; -1 Blue'
         '<br>Highlight: -1<br>Shadow: +1<br>Color: 0<br>Sharpness: +1<br>Noise Reduction: -2')
# JPEG header for exercising envelope checks, never rendered.
header = bytes.fromhex('ffd8ffc00011080258032003012200021101031101')+bytes(1500)+b'\xff\xd9'


def doc(url, body):
    return (f'<link rel="canonical" href="{url}"><article><header class="entry-header">'
            f'<span>by Ritchie Roesch</span></header><div class="entry-content">{body}</div></article>')


def recipe(url,film='Provia'):
    return doc(url,f'<p>{table.replace("Provia",film)}</p><img src="{image}"><img src="{other}">')


class UpdateTests(unittest.TestCase):
    def setUp(self):
        base=tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.path=Path(base.name)
        self.visits=[]
        self.pages={post:recipe(post), image:header, other:header}
        self.articles={post:'Morning Larch'}
        self.stamp='1'
        self.stop=False
        self.events=[]
        patcher=patch('syncfx.engine.Client',side_effect=self.client)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher=patch.object(parser, 'directory', wraps=lambda pages: original({'V':pages['V']}))
        original=parser.directory
        patcher.start()
        self.addCleanup(patcher.stop)

    def client(self,cancelled):
        c=network.Client(cancelled)
        c.get=self.fetch
        return c

    def fetch(self,url):
        self.visits.append(url)
        if url in parser.SECTIONS.values():
            links=''.join(f'<p class="has-huge-font-size"><a href="{link}">{title}</a></p>'
                          for link,title in self.articles.items())
            return doc(url,links).encode()
        if url==network.BASE+'sitemap.xml':
            return f'<urlset><url><loc>{post}</loc><lastmod>{self.stamp}</lastmod></url></urlset>'.encode()
        if url not in self.pages:
            raise network.Unavailable()
        b=self.pages[url]
        return b if isinstance(b,bytes) else b.encode()

    def update(self,all_photos=False):
        self.visits.clear()
        result=engine.sync(self.path,self.events.append,lambda:self.stop,all_photos)
        self.assertEqual(result['phase'],'done',result)
        self.assertEqual(result['failed'],0)
        return result

    def rows(self):
        return engine.read_library(self.path)['rows']

    def test_initial_cache_gallery_and_repair(self):
        r=self.update()
        self.assertEqual((r['added'],r['count'],r['downloaded']),(1,1,1))
        self.assertTrue(self.rows()[0]['localPhoto'])
        self.assertNotIn(other,self.visits)
        r=self.update()
        self.assertEqual((r['added'],r['reused'],r['downloaded']),(0,1,0))
        self.assertNotIn(post,self.visits)
        self.assertEqual(self.update(True)['downloaded'],1)
        self.assertEqual(len(self.rows()[0]['samples']),1)
        file=self.path/'photos'/(self.rows()[0]['photoID']+'.jpg')
        file.write_bytes(b'truncated')
        self.assertEqual(self.update()['downloaded'],1)
        self.assertEqual(file.read_bytes(),header)
        self.assertEqual(len(self.rows()[0]['samples']),1)

    def test_changed_new_and_disappeared(self):
        self.update()
        self.stamp='2'
        self.pages[post]=recipe(post,'Velvia')
        self.articles[extra]='Another example'
        self.pages[extra]=recipe(extra)
        r=self.update()
        self.assertEqual((r['added'],r['changed'],r['downloaded']),(1,1,0))
        self.assertEqual(self.rows()[0]['settings']['filmSimulation'],'Velvia')
        del self.articles[post]
        self.assertEqual(self.update()['count'],2)

    def test_cancel_before_publish_then_resume(self):
        def stop(event):
            self.stop=event['phase']=='saving'
        r=engine.sync(self.path,stop,lambda:self.stop)
        self.assertEqual(r['phase'],'cancelled')
        self.assertIsNone(engine.read_library(self.path))
        self.stop=False
        self.assertEqual(self.update()['reused'],1)
        self.assertNotIn(post,self.visits)
        self.assertNotIn(image,self.visits)

    def test_bad_update_preserves_committed_library(self):
        self.update()
        before=self.rows()
        self.stamp='2'
        self.pages[post]=doc(post,'<p>unrecognized</p>')
        result=engine.sync(self.path,lambda e:None,lambda:False)
        self.assertEqual(result['phase'],'error')
        self.assertEqual(self.rows(),before)

    def test_lock_and_robots_and_offsite_links(self):
        with engine.exclusive(self.path):
            result=engine.sync(self.path,lambda e:None,lambda:False)
            self.assertEqual(result['phase'],'error')
        client=network.Client(lambda:False)
        with patch.object(network,'transport',return_value=(200,b'User-agent: *\nDisallow: /\n')) as tx:
            with self.assertRaises(network.Unavailable):
                client.get('https://example.org/')
            tx.assert_not_called()
            with self.assertRaises(network.Unavailable):
                client.get(post)
            tx.assert_called_once()
        client=network.Client(lambda:False)
        with patch.object(network,'transport',return_value=(429,b'')):
            with self.assertRaises(network.Paused):
                client.get(index)


if __name__=='__main__':
    unittest.main()
