from typing import Dict, Any, List, Optional, Tuple
import uuid
import copy
import asyncio
from utils.logger import logger


class AllocatedResource:
    def __init__(self, name: str, acquire_group: List[Any], value: Any):
        self.id: str = str(uuid.uuid4())
        self.name: str = name
        self.acquire_group: List[Any] = acquire_group
        self.value: Any = value


class ResourcePool:
    def __init__(self, name: str, resource: Dict[str, Any]):
        self.name: str = name
        self.value_type: str = self._infer_value_type(resource)
        self.total_resource: Dict[str, Any] = copy.deepcopy(resource)
        self.available_resource: Dict[str, Any] = copy.deepcopy(resource)
        self.allocated_resources: Dict[str, AllocatedResource] = {}
        self._lock: asyncio.Lock = asyncio.Lock()
    
    def _infer_value_type(self, resource: Any) -> str:
        if isinstance(resource, int):
            return "int"
        elif isinstance(resource, list):
            return "list"
        elif isinstance(resource, dict):
            if not resource:
                raise ValueError("Empty dict resource is not supported")
            for value in resource.values():
                return self._infer_value_type(value)
        raise ValueError(f"Unsupported resource type: {type(resource)}")
        
    def _navigate(self, resource_dict: Dict, path: List[str]) -> Any:
        current = resource_dict
        for key in path:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                raise KeyError(f"Path {path} not found in resource")
        return current
    
    def _set_value_at_path(self, resource_dict: Dict, path: List[str], value: Any):
        current = resource_dict
        for key in path[:-1]:
            current = current[key]
        current[path[-1]] = value
    
    def _find_available_node(self, node: Any, request_count: int, current_path: List[str]) -> Optional[List[str]]:
        if isinstance(node, int) or isinstance(node, list):
            if isinstance(node, int):
                available_count = node
            elif isinstance(node, list):
                available_count = len(node)
            
            if available_count >= request_count:
                return current_path
            return None
        elif isinstance(node, dict):
            for key, value in node.items():
                result = self._find_available_node(value, request_count, current_path + [key])
                if result is not None:
                    return result
        return None
    
    def _get_total_count_at_path(self, node: Any) -> int:
        if isinstance(node, int):
            return node
        elif isinstance(node, list):
            return len(node)
        elif isinstance(node, dict):
            total = 0
            for value in node.values():
                total += self._get_total_count_at_path(value)
            return total
        return 0
    
    def check_request_count(self, path_prefix: List[str], request_count: int):
        if request_count <= 0:
            raise ValueError(f"request_count must be positive, got {request_count}")
        
        if path_prefix:
            try:
                total_node = self._navigate(self.total_resource, path_prefix)
            except KeyError:
                raise ValueError(f"Path {path_prefix} not found")
        else:
            total_node = self.total_resource
        
        # 检查请求数量是否超出总资源数量
        total_count = self._get_total_count_at_path(total_node)
        if request_count > total_count:
            raise ValueError(f"Requested {request_count} resources exceeds total available {total_count} at path {path_prefix}")

    def allocate(self, path_prefix: List[str], request_count: int) -> Optional[AllocatedResource]:
        if request_count <= 0:
            raise ValueError(f"request_count must be positive, got {request_count}")
        
        # 导航到指定层级
        if path_prefix:
            try:
                start_node = self._navigate(self.available_resource, path_prefix)
                total_node = self._navigate(self.total_resource, path_prefix)
            except KeyError as e:
                raise ValueError(f"Path {path_prefix} not found: {e}")
        else:
            start_node = self.available_resource
            total_node = self.total_resource
        
        # 检查请求数量是否超出总资源数量
        total_count = self._get_total_count_at_path(total_node)
        if request_count > total_count:
            raise ValueError(f"Requested {request_count} resources exceeds total available {total_count} at path {path_prefix}")
        
        # 在该层级下搜索满足条件的节点
        relative_path = self._find_available_node(start_node, request_count, [])
        if relative_path is None:
            return None
        
        full_path = path_prefix + relative_path
        
        available_resource = self._navigate(self.available_resource, full_path)
        
        if self.value_type == "int":
            allocated_resource = request_count
            remaining_resource = available_resource - request_count
        elif self.value_type == "list":
            allocated_resource = available_resource[:request_count]
            remaining_resource = available_resource[request_count:]
        else:
            raise ValueError(f"Unsupported value_type: {self.value_type}")
        
        self._set_value_at_path(self.available_resource, full_path, remaining_resource)
        
        allocated = AllocatedResource(
            name=self.name,
            acquire_group=full_path,
            value=allocated_resource
        )
        self.allocated_resources[allocated.id] = allocated
        
        return allocated
        
    def reclaim(self, resource: AllocatedResource) -> bool:
        if resource.id not in self.allocated_resources:
            return False
        
        current_resource = self._navigate(self.available_resource, resource.acquire_group)
        if self.value_type == "int":
            self._set_value_at_path(self.available_resource, resource.acquire_group, current_resource + resource.value)
        elif self.value_type == "list":
            current_resource.extend(resource.value)
        
        del self.allocated_resources[resource.id]
        return True
        
    def update(self, new_resource: Dict):
        self._update_recursive(
            self.total_resource,
            self.available_resource,
            new_resource,
            []
        )
        self.total_resource = copy.deepcopy(new_resource)
    
    def _update_recursive(self, old_total: Any, available: Any, new_total: Any, path: List[str]):
        if isinstance(new_total, int) or isinstance(new_total, list):
            if isinstance(new_total, int):
                old_value = old_total if isinstance(old_total, int) else 0
                delta = new_total - old_value
                if path:
                    current_available = self._navigate(available, path[:-1]) if len(path) > 1 else available
                    current_available[path[-1]] = current_available.get(path[-1], 0) + delta
            elif isinstance(new_total, list):
                old_list = old_total if isinstance(old_total, list) else []
                added = [item for item in new_total if item not in old_list]
                removed = [item for item in old_list if item not in new_total]
                if path:
                    current_available = self._navigate(available, path)
                else:
                    current_available = available
                # 添加新增元素
                if isinstance(current_available, list):
                    current_available.extend(added)
                    # 移除已删除元素（仅移除未分配的）
                    for item in removed:
                        if item in current_available:
                            current_available.remove(item)
        elif isinstance(new_total, dict):
            for key, value in new_total.items():
                if isinstance(old_total, dict) and key in old_total:
                    self._update_recursive(old_total[key], available, value, path + [key])
                else:
                    self._add_new_node(available, path, key, value)
            if isinstance(old_total, dict):
                for key in old_total:
                    if key not in new_total:
                        self._remove_node(available, path, key)
    
    def _add_new_node(self, available: Dict, path: List[str], key: str, value: Any):
        if path:
            current = self._navigate(available, path)
        else:
            current = available
        current[key] = copy.deepcopy(value)
    
    def _remove_node(self, available: Dict, path: List[str], key: str):
        if path:
            current = self._navigate(available, path)
        else:
            current = available
        if key in current:
            del current[key]
        
    def get_available(self) -> Dict[str, Any]:
        return self.available_resource
    
    def get_total(self) -> Dict[str, Any]:
        return self.total_resource
    
    def get_allocated(self) -> Dict[str, AllocatedResource]:
        return self.allocated_resources


class ResourceManager:    
    def __init__(self):
        self.resource_pools: Dict[str, ResourcePool] = {}
        self._global_lock = asyncio.Lock()
    
    async def _get_pool(self, name: str, resource: Optional[Dict] = None) -> ResourcePool:
        async with self._global_lock:
            if name not in self.resource_pools:
                if resource is None:
                    raise ValueError("Resource must be provided when creating a new pool")
                pool = ResourcePool(name, resource)
                self.resource_pools[name] = pool

            return self.resource_pools[name]
    
    async def register_resource(self, name: str, resource: Dict):
        async with self._global_lock:
            if name in self.resource_pools:
                return
            pool = ResourcePool(name, resource)
            self.resource_pools[name] = pool
            logger.info(f"[Pool: {pool.name}]  Total Resource: {pool.get_total()}")
    
    async def acquire_resource(self, name: str, acquire_group: List[str], request_count: int) -> Optional[AllocatedResource]:
        pool = await self._get_pool(name)
        
        async with pool._lock:
            return pool.allocate(acquire_group, request_count)
    
    async def release_resource(self, resource: AllocatedResource):
        pool = await self._get_pool(resource.name)
        
        async with pool._lock:
            pool.reclaim(resource)
    
    async def update_resource(self, name: str, new_resource: Dict):
        pool = await self._get_pool(name, new_resource)
        
        async with pool._lock:
            pool.update(new_resource)
        
        logger.info(f"[Pool: {pool.name}]  Total Resource: {pool.get_total()}")
    
    async def get_available_resource(self, name: str) -> Dict[str, Any]:
        pool = await self._get_pool(name)
        
        async with pool._lock:
            return pool.get_available()
    
    async def get_total_resource(self, name: str) -> Dict[str, Any]:
        pool = await self._get_pool(name)
        
        async with pool._lock:
            return pool.get_total()
    
    async def get_allocated_resources(self, name: str) -> Dict[str, AllocatedResource]:
        pool = await self._get_pool(name)
        
        async with pool._lock:
            return pool.get_allocated()
    
    async def check_resource_request(self, resource_params: Dict[str, Tuple[str, List[str], int]]):
        async with self._global_lock:
            for name, (resource_type, group, request_count) in resource_params.items():
                if resource_type not in self.resource_pools:
                    raise ValueError(f"Resource pool '{resource_type}' not found")
                pool = self.resource_pools[resource_type]
                pool.check_request_count(group, request_count)

    async def acquire_resources_batch(self, resource_params: Dict[str, Tuple[str, List[str], int]]) -> Optional[Dict[str, AllocatedResource]]:
        async with self._global_lock:
            allocated_resources: Dict[str, AllocatedResource] = {}
            try:
                for name, (resource_type, group, request_count) in resource_params.items():
                    if resource_type not in self.resource_pools:
                        raise ValueError(f"Resource pool '{resource_type}' not found")
                    pool = self.resource_pools[resource_type]
                    allocated = pool.allocate(group, request_count)
                    if allocated is None:
                        for _, res in allocated_resources.items():
                            res_pool = self.resource_pools[res.name]
                            res_pool.reclaim(res)
                        return None
                    allocated_resources[name] = allocated
                return allocated_resources
            except Exception as e:
                for _, res in allocated_resources.items():
                    res_pool = self.resource_pools[res.name]
                    res_pool.reclaim(res)
                raise
    
    async def release_resources_batch(self, allocated_resources: Dict[str, AllocatedResource]):
        async with self._global_lock:
            for name, resource in allocated_resources.items():
                if resource.name in self.resource_pools:
                    pool = self.resource_pools[resource.name]
                    pool.reclaim(resource)

resource_manager = ResourceManager()

async def register_resource(name: str, resource: Dict):
    return await resource_manager.register_resource(name, resource)

async def acquire_resource(name: str, acquire_group: List[str], request_count: int) -> Optional[AllocatedResource]:
    return await resource_manager.acquire_resource(name, acquire_group, request_count)

async def release_resource(resource: AllocatedResource):
    return await resource_manager.release_resource(resource)

async def update_resource(name: str, new_resource: Dict):
    return await resource_manager.update_resource(name, new_resource)

async def get_available_resource(name: str) -> Dict[str, Any]:
    return await resource_manager.get_available_resource(name)

async def get_total_resource(name: str) -> Dict[str, Any]:
    return await resource_manager.get_total_resource(name)

async def get_allocated_resources(name: str) -> Dict[str, AllocatedResource]:
    return await resource_manager.get_allocated_resources(name)

async def acquire_resources_batch(resource_params: Dict[str, Tuple[str, List[str], int]]) -> Optional[Dict[str, AllocatedResource]]:
    return await resource_manager.acquire_resources_batch(resource_params)

async def release_resources_batch(allocated_resources: Dict[str, AllocatedResource]):
    return await resource_manager.release_resources_batch(allocated_resources)
    
async def check_resource_request(resource_params: Dict[str, Tuple[str, List[str], int]]):
    return await resource_manager.check_resource_request(resource_params)
