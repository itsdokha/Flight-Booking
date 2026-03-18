import grpc


class ApiKeyServerInterceptor(grpc.ServerInterceptor):
    def __init__(self, expected_api_key: str):
        self.expected_api_key = expected_api_key

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None:
            return None
        metadata = dict(handler_call_details.invocation_metadata or [])
        if metadata.get("x-api-key") == self.expected_api_key:
            return handler

        def abort(request, context):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "invalid service credentials")

        return grpc.unary_unary_rpc_method_handler(
            abort,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )
