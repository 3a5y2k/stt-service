"""Download public single videos through a constrained HTTPS tunnel."""
import asyncio
import ipaddress
import re
import socket
import sys
from urllib.parse import parse_qs, urlsplit

YOUTUBE_ID = r'[a-zA-Z0-9_-]{11}'
EGRESS = ('youtube.com', 'youtu.be', 'googlevideo.com', 'youtubei.googleapis.com',
          'vimeo.com', 'vimeocdn.com', 'dailymotion.com', 'dmcdn.net')


def canonical_video(value):
    if len(value) > 2048 or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError('Ungültiger Videolink')
    url = urlsplit(value)
    if url.scheme != 'https' or url.username is not None or url.password is not None or url.port not in (None, 443):
        raise ValueError('Nur öffentliche HTTPS-Videolinks verwenden')
    host, path = url.hostname, url.path.rstrip('/')
    if host in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'):
        if host != 'youtu.be' and path == '/watch':
            candidate = parse_qs(url.query).get('v', [''])[0]
        elif host == 'youtu.be':
            candidate = path[1:]
        else:
            m = re.fullmatch(r'/(?:shorts|live|embed)/(' + YOUTUBE_ID + r')', path)
            candidate = m[1] if m else ''
        if re.fullmatch(YOUTUBE_ID, candidate):
            return 'youtube', 'https://www.youtube.com/watch?v=' + candidate
    if host in ('vimeo.com', 'www.vimeo.com', 'player.vimeo.com'):
        m = re.fullmatch(r'/(?:video/)?([0-9]{1,15})', path)
        if m:
            return 'vimeo', 'https://vimeo.com/' + m[1]
    if host in ('dailymotion.com', 'www.dailymotion.com', 'dai.ly'):
        m = re.fullmatch(r'/(?:video/)?([a-zA-Z0-9]{3,24})', path)
        if m:
            return 'dailymotion', 'https://www.dailymotion.com/video/' + m[1]
    raise ValueError('Nur öffentliche Einzelvideos von YouTube, Vimeo oder Dailymotion werden unterstützt')


def public_ip(value):
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast and not address.is_reserved


async def tunnel(reader, writer):
    peer = None
    tasks = []
    try:
        async with asyncio.timeout(12):
            header = await reader.readuntil(b'\r\n\r\n')
            match = re.fullmatch(rb'CONNECT ([a-zA-Z0-9.-]{1,253}):443 HTTP/1\.[01]', header.split(b'\r\n', 1)[0])
            host = match[1].decode().lower() if match else ''
            if not any(host == domain or host.endswith('.' + domain) for domain in EGRESS):
                writer.write(b'HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n')
                await writer.drain()
                return
            addresses = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            # Pin the validated IP for each connection; the provider hostname is still verified by TLS.
            for family, _, _, _, address in sorted(addresses, key=lambda item: item[0] != socket.AF_INET):
                if not public_ip(address[0]):
                    continue
                try:
                    remote, peer = await asyncio.wait_for(asyncio.open_connection(address[0], 443, family=family), 3)
                    break
                except (OSError, TimeoutError):
                    pass
            if peer is None:
                return
            writer.write(b'HTTP/1.1 200 Connection established\r\n\r\n')
            await writer.drain()

        async def copy(src, dst):
            while data := await src.read(65536):
                dst.write(data)
                await dst.drain()

        tasks = [asyncio.create_task(copy(reader, peer)), asyncio.create_task(copy(remote, writer))]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except (OSError, ValueError, EOFError, TimeoutError, asyncio.LimitOverrunError):
        pass
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if peer:
            peer.close()
        writer.close()


async def download(url, directory, size_limit):
    # No cookies/accounts, arbitrary extractors, HLS/ffmpeg network downloads or playlists.
    service, canonical = canonical_video(url)
    extractor = {'youtube': 'youtube', 'vimeo': 'vimeo', 'dailymotion': 'Dailymotion'}[service]
    proxy = await asyncio.start_server(tunnel, '127.0.0.1', 0, limit=8192)
    port = proxy.sockets[0].getsockname()[1]
    async with proxy:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, '-m', 'yt_dlp', '--ignore-config', '--no-plugin-dirs', '--no-playlist',
            '--use-extractors', extractor, '--proxy', f'http://127.0.0.1:{port}',
            '--socket-timeout', '12', '--retries', '1', '--max-filesize', str(size_limit),
            '--match-filters', 'duration <= 7200 & !is_live', '--no-cache-dir',
            '-f', 'bestaudio[protocol=https]/best[protocol=https]', '-o', str(directory / 'download.%(ext)s'),
            '--', canonical, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            await asyncio.wait_for(proc.wait(), 120)
        except (TimeoutError, asyncio.CancelledError):
            if proc.returncode is None:
                proc.kill()
            await proc.wait()
            raise
    files = [p for p in directory.glob('download.*') if p.suffix not in ('.part', '.ytdl')]
    if proc.returncode or len(files) != 1 or not 0 < files[0].stat().st_size <= size_limit:
        raise ValueError('Download nicht möglich: Video nicht öffentlich, kein unterstützter Audiostream oder Limit überschritten')
    return files[0], service
