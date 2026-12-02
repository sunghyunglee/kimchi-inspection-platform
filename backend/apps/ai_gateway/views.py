from rest_framework.response import Response
from rest_framework.views import APIView


class SentimentAnalysisAPIView(APIView):

    def post(self, request):
        text = request.data.get("text")
        return Response({"message": "AI 분석 요청", "text": text})
