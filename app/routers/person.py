import app.service.person as service
from app.routers.admin import router as admin_router
from app.routers.common import create_user_router, register_default_admin_routes
from app.types import AgentRoute

ROUTE = AgentRoute.person
router = create_user_router(
    route=ROUTE,
    service=service,
    before_routes=[lambda router: router.post("/me")(service.get_or_create_own)],
)
register_default_admin_routes(router=admin_router, service=service, route=ROUTE)
