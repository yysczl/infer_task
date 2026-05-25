#!/usr/bin/env python3
import argparse
import asyncio
import random
import aiohttp
from aiohttp import web
from utils.http_convert import add_http_prefix
from utils.printer import print_stderr

config = {
    'proxy_listen_port': None,
    'worker_pod_ip': None,
    'worker_pod_port': None,
    'business': None
}

active_ips = []


async def fetch_active_ips():
    global active_ips
    while True:
        try:
            api_url = add_http_prefix("localhost:18860/active_ips")
            timeout = aiohttp.ClientTimeout(total=10)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(api_url) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if data.get('status') == 'success' and data.get('result'):
                            active_ips = data['result']
                        else:
                            print_stderr(f"[Proxy IP] 接口返回异常: {data}")
                    else:
                        print_stderr(f"[Proxy IP] 请求失败, status: {resp.status}")
        except Exception as e:
            print_stderr(f"[Proxy IP] 获取活跃IP失败: {e}")
        
        await asyncio.sleep(10)


def get_target_host():
    if active_ips:
        return random.choice(active_ips)
    else:
        raise Exception("No active IPs available")        


async def proxy_handler(request: web.Request) -> web.StreamResponse:
    timeout = aiohttp.ClientTimeout(total=300)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            target_server_host = get_target_host()
            target_url = add_http_prefix(f"{target_server_host}:8099{request.path_qs}")

            body = await request.read()
            headers = dict(request.headers)
            
            headers['llm-route-use-api-proxy'] = '1'
            headers['llm-worker-pod-ip'] = config['worker_pod_ip']
            headers['llm-worker-pod-port'] = str(config['worker_pod_port'])
            headers['llm-business-id'] = config['business']
            print_stderr(f"Proxy request target_url: {target_url}, headers: {headers}")
            
            upstream_resp = await session.request(
                method=request.method,
                url=target_url,
                headers=headers,
                data=body,
                allow_redirects=True
            )
        except Exception as e:
            print_stderr(f"Proxy error: {e}")
            return web.json_response({"error": f"Bad gateway: {str(e)}"}, status=502)

        headers = upstream_resp.headers.copy()
        response = web.StreamResponse(status=upstream_resp.status, headers=headers)
        await response.prepare(request)
        
        try:
            async for chunk in upstream_resp.content.iter_any():
                await response.write(chunk)
        except Exception as e:
            print_stderr(f"Proxy error during response body: {e} type: {type(e)}")
        finally:
            await response.write_eof()
            await upstream_resp.release()

    return response


async def ready_handler(request: web.Request) -> web.Response:
    return web.Response(text="succ")


async def start_server():
    app = web.Application()
    app.router.add_get('/ready', ready_handler)
    app.router.add_route('*', '/{_:.*}', proxy_handler)
    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, '0.0.0.0', config['proxy_listen_port'])
    await site.start()
    print_stderr(f"Proxy server started on '0.0.0.0':{config['proxy_listen_port']}")
    
    asyncio.create_task(fetch_active_ips())
    
    while True:
        await asyncio.sleep(3600)


def main():
    parser = argparse.ArgumentParser(description='Proxy Server')
    parser.add_argument('--port', type=int, default=8080, help='APIProxy Port to bind')
    parser.add_argument('--worker-host', type=str, default='', help='Worker host IP')
    parser.add_argument('--worker-port', type=int, default=8080, help='Worker port to bind')
    parser.add_argument('--business', type=str, default='', help='Business ID')

    args = parser.parse_args()
    
    config['proxy_listen_port'] = str(args.port)
    config['worker_pod_ip'] = args.worker_host
    config['worker_pod_port'] = str(args.worker_port)
    config['business'] = args.business
    
    asyncio.run(start_server())


if __name__ == '__main__':
    main()
