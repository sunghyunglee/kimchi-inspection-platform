from django.contrib import admin


class ReadOnlyModelAdmin(admin.ModelAdmin):
    """
    보기만 되는 admin (추가 · 수정 · 삭제를 막음). 시스템과 API만 쓰는 테이블의 admin이 상속함
    """

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
