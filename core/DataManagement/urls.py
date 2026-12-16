from django.urls import path
from .views import *
from .api.views import *


urlpatterns = [
    path('' , dashboard_index , name='dashboard_index'),
    path('explorer/', data_explorer, name='data_explorer'),
    path('topics', topics, name='data_topics'),
    path('categories/', categories, name='data_categories'),
    path('topics/add/', topic_form, name='add_topic'),
    path('topics/<int:pk>/edit/', topic_form, name='edit_topic'),
    path('categories/add/', category_form, name='add_category'),
    path('categories/<int:pk>/edit/', category_form, name='edit_category'),
    path('indicators/', indicators, name='data_indicators'),
    path('indicators/<int:indicator_id>/', indicator_view, name='data_indicator_view'),
    path('data_entry/', data_entry, name='data_entry'),
    path('data_entry/export/', data_entry_export, name='data_entry_export'),
    path('data_entry/import/', data_entry_import, name='data_entry_import'),


    path('indicators/reorder/', reorder_indicators, name='reorder_indicators'),
    path('indicators/add/', add_indicator_page, name='add_indicator_page'),
    path('indicators/add/submit/', add_indicator, name='add_indicator'),

    # Edit indicator page & form submission
    path('indicators/<int:pk>/edit/', edit_indicator_page, name='edit_indicator_page'),
    path('indicators/<int:pk>/edit/submit/', edit_indicator, name='edit_indicator'),

    ########## Verification #######
    path("verification/", verification_dashboard, name="verification_dashboard"),
    path("verification/<str:model>/", bulk_verify, name="bulk_verify"),


    ###### API ########
    path('api/save-indicator-data-bulk/', save_indicator_data_bulk, name='save_indicator_data_bulk'),



    path('documents/', data_documents, name='data_documents'),
    path('documents/add/', add_document, name='add_document'),
    path('documents/edit/<int:doc_id>/', edit_document, name='edit_document'),


    ######## User Management Dashboard ##########
    path('user-management/', user_management_dashboard, name='user_management_dashboard'),
    path('management/add/', manage_user_form, name='user_add'),
    path('management/edit/<int:user_id>/', manage_user_form, name='user_edit'),
    path('profile/edit/', edit_profile, name='edit_profile'),





    ######## Projects #########
    path('projects/', projects, name='projects_data_management'),
    path('project/add/', manage_project, name='add_project'),
    path('project/edit/<int:pk>/', manage_project, name='edit_project'),
    path('sub_projects/<int:id>' , sub_projects , name='sub_projects_data_management'),
    path('project/<int:parent_id>/sub-projects/add/', manage_sub_project, name='manage_sub_project'),
    path('project/<int:parent_id>/sub-projects/edit/<int:pk>/', manage_sub_project, name='edit_sub_project'),
    path('sub_project_detail/<int:id>/', sub_project_detail, name='detail_sub_project'),
    path('sub_project/<int:id>/update/', update_sub_project_fields, name='update_sub_project_fields'),
    path('sub_project/<int:id>/import/', import_sub_project, name='import_sub_project'),
    path('sub-project/template/', sub_project_template, name='sub_project_template'),




    ######## Audit Log ##########
    path('audit-log/', audit_log_view, name='audit_log_view'),

]
